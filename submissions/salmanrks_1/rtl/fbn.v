// Neural decoder, written from scratch: a filter bank (fbf) and one engine (fb_eng) that computes all layers behind it, one unit after the other.
`default_nettype none
// The front: K read-in columns with one or two filter states each; K / NG columns share a filter.
//   event   x[j] += P[ch][j] for every column j, P = fixed part + loaded part                1 cycle per event
//   OP      double leak: y -= y >> KS, y += x >> KS;  rotation: x -= y >> RS, y -= y >> KS, y += x >> RS      up to 3 cycles, one adder per column
//   then, only before a run of the engine, the filter outputs go to registers, one block after the other: each rounded to steps, less a fixed mean and clipped to 5 bits.
//   One output unit (fb_val) for every column of a block, one cycle per block and per second output of a block
//   post    x -= x >> KS, when the engine has finished
module fbf #(
  parameter integer CE = 1, FN = 8, NG = 1, K = 8, KL = 8, GF = 2, SM = 16, NB = 7, PB = 4, PS = 0, PF = 1,          // KL loaded columns, PB loaded bits of a read-in weight, their shift, PF bits of its fixed part
  parameter [8*NG-1:0] BT = 0, BK = 0, BR = 0,                       // per block: 1 leak, 2 double leak, 3 rotation; its shifts
  parameter [16*NG-1:0] SW = 0,                                      // width of its two state words
  parameter [16*K-1:0] FG = 0,                                       // shift of every output to 1/8 steps (signed), two for each column
  parameter [22*K-1:0] FC = 0, FM = 0                                // 4 - 8 mean; which of its bits are loaded (input fl)
) (
  input wire vck, output wire vs_o, input wire clk, input wire [4:0] cclk, input wire rstn, input wire cfg_v, input wire [9:0] cfg_a, input wire [31:0] cfg_d,       // vck: runs while vs_o is on, for the output registers; clk: gated; cclk: runs only while the configuration is written
  input wire ev, input wire [6:0] ev_ch, input wire start, input wire run, output wire busy,
  input wire [22*K-1:0] fl,
  output wire [95:0] p0_s, input wire [PF*K-1:0] p0,                 // fixed part of the read-in weights: row, value (neat_weights.vh)
  output wire [32*96*((PB*KL + 31)/32)-1:0] pm, input wire [PB*K-1:0] pr,     // loaded part: all words, value of the row
  output wire [10*K-1:0] x, output wire go, output wire skip, input wire done         // values for the engine, its start, a bin without a run, its end
);
  genvar j, g;
  localparam integer KB = K / NG;                                 // columns of a block
  // the control registers run on clk itself, the data registers on gated clocks that arrive later. Everything the control drives
  // therefore comes from a copy that changes at the falling edge: half a period of hold margin instead of long delay chains
  reg [2:0] op_c, op;
  reg go_c, sk_c, dn_c, rn_c, go_r, sk, dn, rn;
  function integer rots(input integer n); integer k; begin rots = 0; for (k = 0; k < n; k = k + 1) if (BT[8*k +: 8] == 3) rots = rots + 1; end endfunction       // rotations among the first n blocks
  localparam integer NQ = NG + rots(NG);            // blocks with one output per column, and the second outputs of the rotations
  localparam [4:0] QL = NQ - 1;
  reg vs_c, vs;                                     // the outputs are taken
  reg [4:0] q_c, q;                                 // the block
  assign go = go_r, skip = sk;
  assign busy = (|op_c) | vs_c | go_c | sk_c | dn_c;
  always @(posedge clk or negedge rstn)
    if (!rstn) begin op_c <= 0; vs_c <= 0; q_c <= 0; go_c <= 0; sk_c <= 0; dn_c <= 0; rn_c <= 0; end
    else begin
      op_c <= {op[1:0], start};
      if (start) rn_c <= run;
      vs_c <= (op[2] & rn) | (vs & (q != QL));
      if (vs) q_c <= (q == QL) ? 5'd0 : q + 5'd1;
      go_c <= vs & (q == QL);
      sk_c <= op[2] & ~rn;
      dn_c <= (op[2] & ~rn) | (done & rn);
    end
  always @(negedge clk or negedge rstn)
    if (!rstn) begin op <= 0; vs <= 0; q <= 0; go_r <= 0; sk <= 0; dn <= 0; rn <= 0; end
    else begin op <= op_c; vs <= vs_c; q <= q_c; go_r <= go_c; sk <= sk_c; dn <= dn_c; rn <= rn_c; end
  reg [6:0] ch;
  reg ev1_c, ev1;
  wire ck_ch;
  esd_cg c_ch (.clk(clk), .en(ev), .gclk(ck_ch));
  always @(posedge ck_ch or negedge rstn) if (!rstn) ch <= 0; else ch <= ev_ch;
  always @(posedge clk or negedge rstn) if (!rstn) ev1_c <= 0; else ev1_c <= ev;
  always @(negedge clk or negedge rstn) if (!rstn) ev1 <= 0; else ev1 <= ev1_c;
  // the second operands are there only until the states take the sums: with zero added to the new state the sums stay as they are, and the adders switch once, not three times.
  // The pulse is the difference of two registers, not a clock: the flow would follow a clock into the adders
  reg h1, h2;
  wire ck_h2, hp;
  esd_cg c_h2 (.clk(clk), .en(ev1 | dn | (|op)), .gclk(ck_h2));
  always @(negedge clk or negedge rstn) if (!rstn) h1 <= 0; else h1 <= h1 ^ (ev1_c | dn_c | (|op_c));
  always @(posedge ck_h2 or negedge rstn) if (!rstn) h2 <= 0; else h2 <= h1;
  assign hp = h1 ^ h2;
  // ---------------------------------------------------------------- the output units
  assign vs_o = vs;
  wire [NQ-1:0] sq;                                 // the block whose outputs are taken: first outputs, then the second ones
  wire [11*K-1:0] z1, z2;                           // both outputs of every column, shifted to 1/8 steps
  wire [5*KB-1:0] vq;
  localparam integer GV = 5;                        // blocks that share a line for their outputs
  wire [5*KB*((NQ + GV - 1)/GV)-1:0] vl;
  generate
    for (g = 0; g < NQ; g = g + 1) begin : g_sq assign sq[g] = vs & (q == g); end
    for (g = 0; g < NQ; g = g + GV) begin : g_vl fb_fang #(.W(5*KB)) f (.e(vs & (q / GV == g / GV)), .a(vq), .x(vl[5*KB*(g/GV) +: 5*KB])); end
    for (j = 0; j < KB; j = j + 1) begin : g_o
      wire [2*NQ-1:0] s;                            // two copies of the lines of the blocks
      fb_fan #(.W(2*NQ)) f (.a({2{sq}}), .x(s));
      wire [10:0] z, c;
      genvar i;
      for (i = 0; i < 11; i = i + 1) begin : g_z
        wire [NQ-1:0] m, n;
        for (g = 0; g < NG; g = g + 1) begin : g_m
          assign m[g] = z1[11*(KB*g + j) + i], n[g] = FM[22*(KB*g + j) + i] ? fl[22*(KB*g + j) + i] : FC[22*(KB*g + j) + i];
          if (BT[8*g +: 8] == 3) begin : g_2 assign m[NG + rots(g)] = z2[11*(KB*g + j) + i], n[NG + rots(g)] = FM[22*(KB*g + j) + 11 + i] ? fl[22*(KB*g + j) + 11 + i] : FC[22*(KB*g + j) + 11 + i]; end
        end
        fb_read #(.N(NQ), .O(1)) u (.m(m), .s(s[NQ*(i / 6) +: NQ]), .o(1'b0), .q(z[i]));
        assign c[i] = |(n & s[NQ*(i / 6) +: NQ]);
      end
      fb_val #(.NB(NB)) v (.x(z), .c(c), .q(vq[5*j +: 5]));
    end
  endgenerate
  fb_store #(.BW(PB*KL), .CE(CE), .FN(FN)) u_p (.clk(cclk), .we(cfg_v), .wa(cfg_a), .wd(cfg_d), .ch(ch), .s(p0_s), .m(pm));
  generate
    for (g = 0; g < NG; g = g + 1) begin : g_b
      localparam integer T = BT[8*g +: 8];
      wire ck_x, ck_y;                              // x gets a gate of its own like y, so that both clocks arrive at the same time (hold from y to x)
      if (T >= 2) begin : g_c
        esd_cg cx (.clk(clk), .en(ev1 | dn | (T == 3 & op[0])), .gclk(ck_x));
        esd_cg cy (.clk(clk), .en(T == 3 ? op[1] | op[2] : op[0] | op[1]), .gclk(ck_y));
      end else begin : g_c esd_cg cx (.clk(clk), .en(ev1 | dn), .gclk(ck_x)); assign ck_y = 1'b0; end
      wire ck_v;
      esd_cg cv (.clk(vck), .en(sq[g]), .gclk(ck_v));
      if (T == 3) begin : g_wc wire ck_w; esd_cg cw (.clk(vck), .en(sq[NG + rots(g)]), .gclk(ck_w)); end
      wire e, dp;
      wire [2:0] o;                                 // the pulses that select the operands of this block
      fb_fan #(.W(5)) f_o (.a({ev1 & hp, dn & hp, op & {3{hp}}}), .x({e, dp, o}));
      for (j = KB*g; j < KB*g + KB; j = j + 1) begin : g_l
        reg [4:0] v;                                // its first output
        always @(posedge ck_v) v <= vl[5*(KB*(g / GV) + j % KB) +: 5];
        assign x[10*j +: 5] = v;
        if (T == 3) begin : g_w
          reg [4:0] w;                              // and its second one
          always @(posedge g_wc.ck_w) w <= vl[5*(KB*((NG + rots(g)) / GV) + j % KB) +: 5];
          assign x[10*j + 5 +: 5] = w;
        end else begin : g_w assign x[10*j + 5 +: 5] = 5'd0; end
        fb_one #(.T(T), .KS(BK[8*g +: 8]), .RS(BR[8*g +: 8]), .W0(SW[16*g +: 8]), .W1(SW[16*g + 8 +: 8]), .GF(GF), .NB(NB), .PB(PB), .PS(PS), .PF(PF), .FG(FG[16*j +: 16])) l (
          .rstn(rstn), .ck_x(ck_x), .ck_y(ck_y), .ev(e), .post(dp), .p(pr[PB*j +: PB]), .p0(p0[PF*j +: PF]), .op(o), .ya(T == 2 ? op[0] | op[1] : op[1] | op[2]), .z1(z1[11*j +: 11]), .z2(z2[11*j +: 11]));
      end
    end
  endgenerate
endmodule
// A column with one filter: the events add to its state, no input sum. T: 1 leak, 2 double leak, 3 rotation
module fb_one #(
  parameter integer T = 1, KS = 2, RS = 2, W0 = 12, W1 = 12, GF = 2, NB = 7, PB = 4, PS = 0, PF = 1, parameter [15:0] FG = 0
) (
  input wire rstn, input wire ck_x, input wire ck_y, input wire ev, input wire post, input wire [PB-1:0] p, input wire [PF-1:0] p0, input wire [2:0] op, input wire ya, output wire [NB+3:0] z1, output wire [NB+3:0] z2);       // ya: the adder works on y
  localparam integer W = (T > 1 && W1 > W0) ? W1 : W0;
  localparam integer SM = (T == 3 && RS < KS) ? RS : KS;             // smallest shift
  localparam integer LS = W - SM + 1, V = (PB + PS > PF ? PB + PS : PF) + 2, LP = GF + V, L = LS > LP ? LS : LP, LB = L < W ? L : W;       // width of a read-in weight, of the operand
  reg signed [W0-1:0] x;
  wire signed [V-1:0] pl = $signed({{(V-PB){p[PB-1] & (PB > 1)}}, p}) <<< PS;     // one loaded bit: 0 or 1
  wire signed [V-1:0] v = pl + $signed(p0);
  wire [LB-1:0] ve = {{(LB-V-GF+1){v[V-1]}}, v[V-2:0], {GF{1'b0}}} & {LB{ev}};
  wire signed [W-1:0] xw = x;
  wire signed [W-1:0] xk = xw >>> KS;
  wire [W-1:0] a, s;
  wire [LB-1:0] b;
  wire c;
  add_u #(.W(W), .L(LB)) add (.a(a), .b(b), .c(c), .s(s));
  always @(posedge ck_x or negedge rstn) if (!rstn) x <= 0; else x <= s[W0-1:0];
  generate
    if (T == 1) begin : g_t
      assign a = xw;
      assign b = ve | (~xk[LB-1:0] & {LB{post}});
      assign c = post;
      fb_shift #(.W(W), .NB(NB), .G(FG[7:0])) z (.w(xw), .x(z1));
      assign z2 = 0;
    end else begin : g_t
      reg signed [W1-1:0] y;
      always @(posedge ck_y or negedge rstn) if (!rstn) y <= 0; else y <= s[W1-1:0];
      wire signed [W-1:0] yw = y;
      wire signed [W-1:0] yk = yw >>> KS;
      wire sy = T == 2 ? op[0] : op[1];             // y -= y >> KS
      wire ay = T == 2 ? op[1] : op[2];             // y += x >> KS or RS
      wire signed [W-1:0] xr = xw >>> RS;
      wire signed [W-1:0] yr = yw >>> RS;
      wire sx = T == 3 & op[0];                     // x -= y >> RS
      assign a = ya ? yw : xw;
      assign b = ve | (~xk[LB-1:0] & {LB{post}}) | (~yk[LB-1:0] & {LB{sy}}) | ((T == 2 ? xk[LB-1:0] : xr[LB-1:0]) & {LB{ay}}) | (~yr[LB-1:0] & {LB{sx}});
      assign c = post | sy | sx;
      fb_shift #(.W(W), .NB(NB), .G(FG[7:0])) z (.w(T == 2 ? yw : xw), .x(z1));
      if (T == 3) begin : g_y fb_shift #(.W(W), .NB(NB), .G(FG[15:8])) z (.w(yw), .x(z2)); end else begin : g_y assign z2 = 0; end
    end
  endgenerate
endmodule
// a filter's state in 1/8 steps
module fb_shift #(parameter integer W = 16, NB = 7, parameter signed [7:0] G = 0) (input wire signed [W-1:0] w, output wire [NB+3:0] x);
  wire signed [W+NB+3:0] e = w, y;
  generate if (G >= 0) begin : p assign y = e >>> G; end else begin : p assign y = e <<< (-G); end endgenerate
  assign x = y[NB+3:0];
endmodule
// a filter output for the engine: the state x in 1/8 steps, plus c = 4 less 8 times its mean, whole steps clipped to -15 .. 15, as a sign and a size
module fb_val #(parameter integer NB = 7) (input wire [NB+3:0] x, input wire [10:0] c, output wire [4:0] q);
  wire signed [NB+3:0] y = x + c;
  wire n = y[NB+3];
  wire over = n ? ~(&y[NB+3:7]) | (y[6:3] == 0) : |y[NB+3:7];
  assign q = {n, over ? 4'd15 : n ? ~y[6:3] + 4'd1 : y[6:3]};
endmodule
// The engine: all layers behind the front. One unit after the other; a unit takes all its inputs at once through an adder tree with weights from
// tables (tree A: x or v, tree B: q; weights 0, +-1, +-2, +-4 and 0, +-1, +-2). No sum is ever kept.
//   v: outputs of the layer before, one bank for all layers;  h: H states of the gated units, kept as h + 16, so that their upper four bits are q.
//   After `go`, the main part:
//     M1: v = clip((x w1 + b) >> s), H1 units, one per cycle;   M2: u = clip((v w2 + b) >> s), H2 units, each times its loaded read-outs
//   and when `st` is on, one step of the recurrent part:
//     XP: v = clip((x wi + b) >> s), H units, and t = 6 + the total of all v
//     GP: every unit takes three cycles, for the gates r and z and for the candidate c, in 1/32:
//       P = (v w m >> (s + k)) + b with m 2^-k = 1 / t, R = q r >> s'
//       r, z = sigmoid(P + R) and c = tanh(P + r R) from tables;  h = c + z (h - c), clipped;  the output is the sum of (2 v + q) times the loaded read-outs
//   With PP = 2 there are two recurrent parts behind the same x: the engine computes XP and GP of one after the other, and adds both to the output.
//   Every shift rounds to the nearest number. The weight lines are on for the first half of a cycle only; everything behind the trees works at the
//   falling edge, and registers in the middle of the cycle stop glitches. The units are counted in Gray code: one line of the decoders changes per cycle
module fb_eng #(
  parameter integer NX = 120, H1 = 128, H2 = 64, H = 96, MP = 1, PP = 1, SH = 0, AV = 13, AU = 12, BI = 12, BW = 6, YB = 20, PW = 11,
  parameter [10*(H2*MP+H*PP)-1:0] OM = 0, OF = 0        // bits of the read-outs that are loaded, values of the others (equal in all sessions)
) (
  input wire clk0, input wire clk, input wire gck, output wire gru, input wire [4:0] cclk, input wire rstn, input wire cfg_o, input wire [10:0] cfg_h, input wire [29:0] cfg_d,      // clk0: the clock, for the banks; clk: gated, for everything else; gck: runs while gru is on, in a step of the recurrent part; cclk: for the loaded words, see neat_decoder.v
  input wire [5*NX-1:0] x, input wire go, input wire st, input wire skip, output wire busy, output wire done,
  output wire signed [YB-1:0] yx, output wire signed [YB-1:0] yy,
  output wire hold, output wire holdb, output wire [15:0] ul, output wire [7:0] uh, output wire [4*PP+2*MP+(H1 > 128)-1:0] l,    // unit, two one-hot halves, and what it is there for: {M1 for the units above 127, c, z, r, XP of every recurrent part, M2, M1 of every main part}
  output wire [5*H1-1:0] ta, output wire [4*H-1:0] tb, input wire [2*AV-1:0] sa, input wire [2*AU-1:0] sb,      // inputs of the trees, and their sums as two words
  input wire signed [BI-1:0] k_b, input wire [2:0] k_sw, input wire [1:0] k_sr         // the unit's constants
);
  localparam [3:0] IDLE = 0, M1 = 1, W1 = 2, M2 = 3, W2 = 4, LD = 5, XP = 6, WX = 7, GP = 8, WG = 9;       // W: wait until the registers are empty; LD: q = the state
  localparam [2:0] KN = 0, KV = 1, KR = 2, KZ = 3, KC = 4, KM = 5, KW = 6;      // what a unit is in the registers for: XP, r, z, c, M1, M2
  genvar i;
  // ---------------------------------------------------------------- control, all from the falling edge
  reg [3:0] s, sn;
  reg go_e;
  localparam integer CW = H1 > 128 ? 8 : 7;          // the counter; units above 127 have the numbers 192 .. 223, the table rows 64 .. 95 of a kind of their own
  reg [CW-1:0] a, an;
  reg [CW-1:0] i1, iw;
  reg [1:0] g, gn;
  reg [1:0] p, pn_;                                        // the main part or the recurrent part
  reg [2:0] k1, k2, k3, k4, k5;
  wire [CW-1:0] low = a & (~a + 1'b1);                 // lowest one
  wire [CW-1:0] nx = (^a) ? a ^ {low[CW-2:0], 1'b0} : {a[CW-1:1], ~a[0]};
  function [CW-1:0] gray(input integer n); gray = n ^ (n >> 1); endfunction
  localparam [CW-1:0] E1 = gray(H1 - 1), E2 = gray(H2 - 1), EH = gray(H - 1);
  wire m1 = (s == M1), m2 = (s == M2), xp = (s == XP), gp = (s == GP);
  wire last = (a == (m1 ? E1 : m2 ? E2 : EH));
  wire empty = ~|{k1, k2, k3, k4, k5};
  always @* begin
    sn = s; an = a; gn = g; pn_ = p;
    case (s)
      IDLE: begin an = 0; gn = 0; pn_ = 0; if (go_e) sn = M1; end
      M1, M2, XP: begin an = last ? {CW{1'b0}} : nx; if (last) sn = s + 4'd1; end
      W1: if (empty) sn = M2;
      W2: if (empty) begin if (p != MP - 1) begin sn = M1; pn_ = 1; end else begin sn = st ? LD : IDLE; pn_ = 0; end end
      LD: sn = (SH && p != 0) ? GP : XP;            // SH: all parts have the input layer of the first one, its v is still there
      WX: if (empty) sn = GP;
      GP: if (g == 2) begin gn = 0; an = last ? {CW{1'b0}} : nx; if (last) sn = WG; end else gn = g + 2'd1;
      WG: if (empty) begin if (p != PP - 1) begin sn = LD; pn_ = p + 2'd1; end else sn = IDLE; end
      default: sn = IDLE;
    endcase
  end
  wire on = (s != IDLE);
  assign gru = (s >= LD);
  wire gn_ = ~gck;                                  // like cn
  reg gph;                                          // the units of the recurrent part follow each other: the lines that read their numbers change once per unit
  reg b_c, dn_c, dn, b;                             // go comes from another clock: taken in the middle of the cycle in which it is steady
  always @(posedge clk or negedge rstn) if (!rstn) begin b_c <= 0; go_e <= 0; dn_c <= 0; end else begin b_c <= go | on; go_e <= go; dn_c <= skip | (empty & ((s == W2 & ~st & (p == MP - 1)) | (s == WG & (p == PP - 1)))); end
  always @(negedge clk or negedge rstn) if (!rstn) dn <= 0; else dn <= dn_c;
  always @(negedge clk or negedge rstn) if (!rstn) begin s <= IDLE; a <= 0; g <= 0; b <= 0; p <= 0; gph <= 0; end
    else begin gph <= (sn == GP) | (sn == WG); s <= sn; a <= an; g <= gn; p <= pn_; b <= (sn == M2) | (sn == W2) | (sn == GP) | (sn == WG) | (b & (sn == IDLE)); end      // b: v in tree A, also until the next run: new values of the front come one by one
  assign busy = b_c | on | dn_c;
  assign done = dn;
  wire ah, iwh;                                     // units above 127
  generate for (i = 0; i < MP; i = i + 1) begin : g_m assign l[2*i +: 2] = {m2, m1 & ~ah} & {2{p == i}}; end endgenerate
  generate if (H1 > 128) begin : g_ah assign ah = a[CW-1]; assign iwh = iw[CW-1]; assign l[4*PP + 2*MP] = m1 & ah; end else begin : g_ah assign ah = 1'b0; assign iwh = 1'b0; end endgenerate
  generate for (i = 0; i < PP; i = i + 1) begin : g_l assign l[4*i + 2*MP +: 4] = {gp & (g == 2), gp & (g == 1), gp & (g == 0), xp} & {4{p == i}}; end endgenerate
  fb_dec2 u_a (.a(a[6:0]), .l(ul), .h(uh));
  wire one = m1 | m2 | xp;                          // layers with one cycle per unit
  wire ck_i1, ck_iw;
  wire cn = ~clk;                                   // everything behind the trees works at the falling edge, when the pulse ends
  // the pulse for the trees, high in the second half of every cycle that reads tables: two registers that differ from one edge to the next. A gated clock would do the
  // same, but the flow follows a clock through the gates behind it and gives every product line a clock tree of its own
  // tree B has a pulse of its own, only for the gates
  reg t1, t2, t3, t4;
  assign hold = t1 ^ t2, holdb = t3 ^ t4;
  always @(posedge clk or negedge rstn) if (!rstn) begin t1 <= 0; t3 <= 0; end else begin t1 <= t1 ^ (one | gp); t3 <= t3 ^ gp; end
  always @(negedge clk or negedge rstn) if (!rstn) begin t2 <= 0; t4 <= 0; end else begin t2 <= t1; t4 <= t3; end
  esd_cg c_i1 (.clk(cn), .en(one | (gp & (g == 2))), .gclk(ck_i1));
  wire k1l = (k1 == KV) | (k1 == KM) | (k1 == KW);  // of a layer
  esd_cg c_iw (.clk(cn), .en(k1l | (k2 == KC)), .gclk(ck_iw));
  always @(negedge clk or negedge rstn) if (!rstn) begin k1 <= 0; k2 <= 0; k3 <= 0; k4 <= 0; k5 <= 0; end
    else begin k1 <= m1 ? KM : m2 ? KW : xp ? KV : gp ? KR + {1'b0, g} : KN; k2 <= k1; k3 <= k2; k4 <= k3; k5 <= k4; end
  always @(posedge ck_i1 or negedge rstn) if (!rstn) i1 <= 0; else i1 <= a;
  always @(posedge ck_iw or negedge rstn) if (!rstn) iw <= 0; else iw <= i1;
  // ---------------------------------------------------------------- banks
  wire [127:0] wd;
  fb_dec u_w (.a(iw[6:0]), .q(wd));
  wire [H-1:0] wh;                                  // recurrent unit i has the i-th number of the counter
  reg [4:0] v2;
  reg [8:0] wr;
  wire ck_q;
  wire [3:0] ck_h;
  wire [4:0] ck_v;                                  // 32 words of the bank each
  wire k2w = (k2 == KW), k2v = (k2 == KV) | (k2 == KM), k5h = (k5 == KC), ck_bd;
  esd_cg c_b (.clk(clk0), .en(k2v | k5h), .gclk(ck_bd));      // the banks' clock: one gate more makes its path about as long as the others
  generate for (i = 0; i < 5; i = i + 1) begin : g_cv if (32 * i < H1) begin : g esd_cg c_v (.clk(ck_bd), .en(k2v & (i == 4 ? iwh : (iw[6:5] == i[1:0]) & ~iwh)), .gclk(ck_v[i])); end else begin : g assign ck_v[i] = 1'b0; end end endgenerate
  generate for (i = 0; i < 4; i = i + 1) begin : g_ch if (H == 96 && i == 2) begin : g assign ck_h[i] = 1'b0; end else begin : g esd_cg c_h (.clk(ck_bd), .en(k5h & (iw[6:5] == i)), .gclk(ck_h[i])); end end endgenerate
  esd_cg c_q (.clk(gck), .en(s == LD), .gclk(ck_q));
  wire [4*H1-1:0] va;
  wire [9*H*PP-1:0] ha;
  wire [H*PP-1:0] whp;                              // of the part that is computed
  wire [10*(H2*MP+H*PP)-1:0] oa, oq;
  assign oa = (oq & OM) | (OF & ~OM);
  wire signed [8:0] h;
  wire [3:0] vo;
  wire [9:0] o;
  generate
    for (i = 0; i < H1; i = i + 1) begin : g_v
      fb_regw #(.W(4), .RS(0)) rv (.ck(ck_v[i / 32]), .rstn(rstn), .en(wd[i < 128 ? i : i - 64]), .d(v2[3:0]), .q(va[4*i +: 4]));
      if (i < NX) begin : g_a assign ta[5*i +: 5] = b ? {1'b0, va[4*i +: 4]} : x[5*i +: 5]; end else begin : g_a assign ta[5*i +: 5] = {1'b0, va[4*i +: 4]}; end
    end
    for (i = 0; i < H; i = i + 1) begin : g_h
      localparam integer N = (H == 96 && i >= 64) ? i + 32 : i;      // the counter leaves out 64 .. 95 with 96 units
      reg [3:0] q;
      assign wh[i] = wd[N];
      wire [4*PP-1:0] hv;
      genvar j;
      for (j = 0; j < PP; j = j + 1) begin : g_p
        assign whp[H*j + i] = wh[i] & (p == j);
        fb_regw #(.W(9), .RV(9'd16)) rh (.ck(ck_h[N / 32]), .rstn(rstn), .en(whp[H*j + i]), .d(wr), .q(ha[9*(H*j + i) +: 9]));
        assign hv[4*j +: 4] = ha[9*(H*j + i) + 5 +: 4];
      end
      wire [3:0] hq;
      if (PP == 3) begin : g3 assign hq = p[1] ? hv[8 +: 4] : p[0] ? hv[4 +: 4] : hv[0 +: 4]; end
      else if (PP == 2) begin : g2 assign hq = p[0] ? hv[4 +: 4] : hv[0 +: 4]; end
      else begin : g1 assign hq = hv; end
      always @(posedge ck_q) q <= {hq[3], hq[3] ? (hq[2:0] == 0 ? 3'd7 : ~hq[2:0] + 3'd1) : hq[2:0]};       // a sign and a size for the tree, -8 counts as -7
      assign tb[4*i +: 4] = q;
    end
    wire [30*((H2*MP + H*PP + 26)/27)-1:0] cd;
    for (i = 0; i < H2*MP + H*PP; i = i + 27) begin : g_cd fb_fan #(.W(30)) f (.a(cfg_d), .x(cd[30*(i/27) +: 30])); end
    for (i = 0; i < H2*MP + H*PP; i = i + 3) begin : g_o                  // three units per word: fewer clock nets
      localparam integer N = (H2*MP + H*PP - i < 3) ? H2*MP + H*PP - i : 3;
      fb_word #(.W(10*N)) w (.clk(cclk[(i / 3) % 4]), .en(cfg_o & (cfg_h == i / 3)), .d(cd[30*(i/27) +: 10*N]), .q(oq[10*i +: 10*N]));
    end
  endgenerate
  wire [H*PP-1:0] wh1, wh2;
  fb_fan #(.W(H*PP)) f_h (.a(whp & {(H*PP){gph}}), .x(wh1));
  fb_fan #(.W(H*PP)) f_o (.a(whp & {(H*PP){gph}}), .x(wh2));
  pick #(.N(H*PP), .W(9)) p_h (.s(wh1), .d(ha), .q(h));
  wire [127:0] sv1 = wd & {128{gph}};
  pick #(.N(128), .W(4)) p_v (.s(sv1), .d(va[511:0]), .q(vo));
  wire [H2*MP-1:0] wo;
  generate for (i = 0; i < MP; i = i + 1) begin : g_wo assign wo[H2*i +: H2] = wd[H2-1:0] & {H2{k2w & (p == i)}}; end endgenerate
  pick #(.N(H2*MP+H*PP), .W(10)) p_o (.s({wh2, wo}), .d(oa), .q(o));
  // ---------------------------------------------------------------- one unit: 1. its sums and constants
  reg [AV-1:0] sva, svb;                            // the last adder is behind the registers: its lines switch once, not with every ripple of the tree
  reg [AU-1:0] sua, sub_;
  wire signed [AV-1:0] sv = sva + svb;
  wire signed [AU-1:0] su = sua + sub_;
  reg signed [BI-1:0] kb;
  reg [2:0] sw;
  reg [1:0] sr;
  always @(negedge clk or negedge rstn) if (!rstn) begin sva <= 0; svb <= 0; kb <= 0; sw <= 0; end else begin {svb, sva} <= sa; kb <= k_b; sw <= k_sw; end
  always @(negedge gck or negedge rstn) if (!rstn) begin sua <= 0; sub_ <= 0; sr <= 0; end else begin {sub_, sua} <= sb; sr <= k_sr; end
  //    2. layers: clipped output. Gates: A times 1 / t, B in the same units
  wire kg = (|k1) & ~k1l;
  wire signed [AV-1:0] iv = sv & {AV{k1l}}, gv = sv & {AV{kg}};
  wire signed [BI-1:0] ib = kb & {BI{k1l}};
  wire [4:0] vn;
  fb_s2v #(.AV(AV), .BW(BI)) s2v (.iv(iv), .kb(ib), .sw(sw), .big(k1 == KW), .vn(vn));
  reg [10:0] t;
  reg [3:0] k;
  integer j;
  always @* begin k = 0; for (j = 1; j < 11; j = j + 1) if (t[j]) k = j; end
  wire [10:0] tn = t << (4'd10 - k);
  wire [3:0] m;
  fb_inv u_i (.a(tn[9:7]), .q(m));
  wire kc = (k1 == KC), k2c = (k2 == KC), k2g = (k2 == KR) | (k2 == KZ) | (k2 == KC);
  reg signed [AV+3:0] pr;
  reg signed [BW-1:0] kb2;
  reg [2:0] sw2;
  reg signed [AU-1:0] ug, uc;                       // what comes from the old state: gates, candidate
  wire signed [AU-1:0] un;
  fb_su #(.AU(AU)) s_u (.su(su), .sr(sr), .un(un));
  wire ck_pr, ck_ug, ck_uc, ck_v2, ck_t;
  esd_cg c_pr (.clk(gn_), .en(kg), .gclk(ck_pr));
  esd_cg c_ug (.clk(gn_), .en(kg & ~kc), .gclk(ck_ug));
  esd_cg c_uc (.clk(gn_), .en(kc), .gclk(ck_uc));
  esd_cg c_v2 (.clk(cn), .en(k1l), .gclk(ck_v2));
  esd_cg c_t (.clk(gn_), .en(k2 == KV), .gclk(ck_t));
  always @(posedge ck_pr or negedge rstn) if (!rstn) begin pr <= 0; kb2 <= 0; sw2 <= 0; end else begin pr <= gv * $signed({1'b0, m}); kb2 <= kb[BW-1:0]; sw2 <= sw; end
  always @(posedge ck_ug or negedge rstn) if (!rstn) ug <= 0; else ug <= un;
  always @(posedge ck_uc or negedge rstn) if (!rstn) uc <= 0; else uc <= un;
  always @(posedge ck_v2 or negedge rstn) if (!rstn) v2 <= 0; else v2 <= vn;
  always @(posedge ck_t or negedge rstn) if (!rstn) t <= 11'd6; else t <= ((iw == 0) ? 11'd6 : t) + {7'd0, v2[3:0]};
  //    3. first half of the cycle: shift and constant, reset gate times the old state; second half: their sum, clipped for the tables
  reg [5:0] r3, z3;
  wire signed [PW-1:0] pn;
  wire signed [AU-1:0] ur;
  fb_s2 #(.AV(AV), .BW(BW), .PW(PW)) s2 (.pr(pr), .kb(kb2), .sw(sw2), .k(k), .pn(pn));
  fb_sc #(.AU(AU)) s_c (.u(uc), .r(r3), .y(ur));
  reg signed [PW-1:0] pm;
  reg signed [AU-1:0] um;
  wire ck_m;
  esd_cg c_m (.clk(gck), .en(k2g), .gclk(ck_m));
  always @(posedge ck_m or negedge rstn) if (!rstn) begin pm <= 0; um <= 0; end else begin pm <= pn; um <= k2c ? ur : ug; end
  wire [4:0] sm;
  wire nn;
  fb_s3 #(.AU(AU), .PW(PW)) s3 (.p(pm), .u(um), .sc(sm), .neg(nn));
  //    4. tables, each with its own input
  reg [4:0] as, at;
  reg ns, nt;
  reg signed [4:0] c3;                              // tanh, 1 / 8
  reg signed [8:0] h1;                              // the old state
  wire [4:0] sg;
  wire [3:0] th;
  wire ck_as, ck_at, ck_r3, ck_z3, ck_c3;
  esd_cg c_as (.clk(gn_), .en(k2g & ~k2c), .gclk(ck_as));
  esd_cg c_at (.clk(gn_), .en(k2c), .gclk(ck_at));
  esd_cg c_r3 (.clk(gn_), .en(k3 == KR), .gclk(ck_r3));
  esd_cg c_z3 (.clk(gn_), .en(k3 == KZ), .gclk(ck_z3));
  esd_cg c_c3 (.clk(gn_), .en(k3 == KC), .gclk(ck_c3));
  always @(posedge ck_as or negedge rstn) if (!rstn) begin as <= 0; ns <= 0; end else begin as <= sm; ns <= nn; end
  always @(posedge ck_at or negedge rstn) if (!rstn) begin at <= 0; nt <= 0; end else begin at <= sm; nt <= nn; end
  fb_sig u_s (.a(as), .q(sg));
  fb_tanh u_t (.a(at), .q(th));
  wire [5:0] sf = ns ? {1'b0, sg} : 6'd32 - {1'b0, sg};   // sigmoid, 1 / 32
  always @(posedge ck_r3 or negedge rstn) if (!rstn) r3 <= 0; else r3 <= sf;
  always @(posedge ck_z3 or negedge rstn) if (!rstn) z3 <= 0; else z3 <= sf;
  always @(posedge ck_c3 or negedge rstn) if (!rstn) begin c3 <= 0; h1 <= 9'd16; end else begin c3 <= nt ? ~{1'b0, th} + 5'd1 : {1'b0, th}; h1 <= h; end
  //    5. new state, kept as h + 16: first half the difference, second half its part
  reg signed [9:0] df;
  reg [5:0] zm;
  wire ck_d, ck_wr;
  esd_cg c_d (.clk(gck), .en(k4 == KC), .gclk(ck_d));
  esd_cg c_wr (.clk(gn_), .en(k4 == KC), .gclk(ck_wr));
  wire signed [9:0] dn_ = h1 - $signed({c3, 5'd16});
  always @(posedge ck_d or negedge rstn) if (!rstn) begin df <= 0; zm <= 0; end else begin df <= dn_; zm <= z3; end
  wire [8:0] hc;
  fb_s4 s4 (.c3(c3), .df(df), .z(zm), .hc(hc));
  always @(posedge ck_wr or negedge rstn) if (!rstn) wr <= 0; else wr <= hc;
  //    6. bank and read-out: 4 u of the main part, 2 v + q of the recurrent part; the first unit starts a new sum, a second recurrent part goes on with it
  wire k5c = (k5 == KC), ck_ym, ck_yr;
  esd_cg c_ym (.clk(cn), .en(k2w), .gclk(ck_ym));
  esd_cg c_yr (.clk(gn_), .en(k5c), .gclk(ck_yr));
  wire [7:0] ys = k5c ? {3'b000, vo, 1'b0} + {{4{wr[8]}}, wr[8:5]} : {1'b0, v2 & {5{k2w}}, 2'b00};
  wire signed [YB-1:0] px, py;
  fb_s5 #(.YB(YB)) s5 (.ys(ys), .ox(o[4:0]), .oy(o[9:5]), .px(px), .py(py));
  reg signed [YB-1:0] mx, my, rx, ry;
  wire signed [YB-1:0] bx = (k5c ? rx : mx) & {YB{|iw | (|p)}}, by = (k5c ? ry : my) & {YB{|iw | (|p)}};
  wire signed [YB-1:0] nxs = bx + px, nys = by + py;
  always @(posedge ck_ym or negedge rstn) if (!rstn) begin mx <= 0; my <= 0; end else begin mx <= nxs; my <= nys; end
  always @(posedge ck_yr or negedge rstn) if (!rstn) begin rx <= 0; ry <= 0; end else begin rx <= nxs; ry <= nys; end
  assign yx = mx + rx, yy = my + ry;
endmodule
// a layer's output: (sum + constant) / 2^sw to the nearest number, clipped to 0 .. 15, or to 0 .. 31 with big
module fb_s2v #(parameter integer AV = 13, BW = 12) (input wire signed [AV-1:0] iv, input wire signed [BW-1:0] kb, input wire [2:0] sw, input wire big, output wire [4:0] vn);
  localparam integer W = (AV > BW ? AV : BW) + 1;
  wire signed [W-1:0] ib = iv + kb;
  wire signed [W:0] vs = $signed({ib, 1'b0}) >>> sw;        // the last bit is the one shifted out last
  wire signed [W:0] vt = $signed(vs[W:1]) + $signed({1'b0, vs[0]});
  assign vn = vt[W] ? 5'd0 : (|vt[W-1:5]) | (vt[4] & ~big) ? {big, 4'd15} : vt[4:0];
endmodule
module fb_s5 #(parameter integer YB = 20) (input wire signed [7:0] ys, input wire signed [4:0] ox, input wire signed [4:0] oy, output wire signed [YB-1:0] px, output wire signed [YB-1:0] py);
  wire signed [12:0] ax = ox * ys, ay = oy * ys;
  assign px = ax;
  assign py = ay;
endmodule
module fb_s2 #(parameter integer AV = 13, BW = 12, PW = 11) (input wire signed [AV+3:0] pr, input wire signed [BW-1:0] kb, input wire [2:0] sw, input wire [3:0] k, output wire signed [PW-1:0] pn);
  wire [3:0] jp = {1'b0, sw} + k - 4'd5;            // sw is 3 or more, k 2 or more
  wire signed [AV+8:0] ps = $signed({pr, 5'b00000}) >>> jp;
  assign pn = $signed(ps[AV+8:1]) + $signed({1'b0, ps[0]}) + kb;
endmodule
module fb_su #(parameter integer AU = 12) (input wire signed [AU-1:0] su, input wire [1:0] sr, output wire signed [AU-1:0] un);
  wire signed [AU:0] us = $signed({su, 1'b0}) >>> sr;
  assign un = $signed(us[AU:1]) + $signed({1'b0, us[0]});
endmodule
module fb_sc #(parameter integer AU = 12) (input wire signed [AU-1:0] u, input wire [5:0] r, output wire signed [AU-1:0] y);
  wire signed [AU+5:0] m = u * $signed({1'b0, r}) + $signed(6'd16);        // r is 32 at most
  assign y = $signed(m[AU+4:5]);
endmodule
module fb_s3 #(parameter integer AU = 12, PW = 11) (input wire signed [PW-1:0] p, input wire signed [AU-1:0] u, output wire [4:0] sc, output wire neg);
  localparam integer W = (PW > AU ? PW : AU) + 1;
  wire signed [W-1:0] ss = p + u;
  wire [W-1:0] sm = (ss[W-1] ? ~ss + 1'b1 : ss) + 3'd4;       // size, plus one half of a step
  assign neg = ss[W-1];
  assign sc = (sm[W-1:3] > 24) ? 5'd24 : sm[7:3];
endmodule
module fb_s4 (input wire signed [4:0] c3, input wire signed [9:0] df, input wire [5:0] z, output wire [8:0] hc);
  wire signed [16:0] dz = df * $signed({1'b0, z}) + $signed(6'd16);        // z is 32 at most
  wire signed [11:0] hn = $signed({c3, 5'd16}) + $signed(dz[16:5]);
  assign hc = (hn > 255) ? 9'd255 : (hn < -240) ? -9'd240 : hn[8:0];
endmodule
// unit in Gray code, one-hot: 1 of 16 and 1 of 8, or 1 of 6 for 96 units (the counter leaves out 64 .. 95)
module fb_dec2 #(parameter integer H = 128) (input wire [6:0] a, output wire [15:0] l, output wire [H/16-1:0] h);
  wire [7:0] f = {a[6:4] == 3'd7, a[6:4] == 3'd6, a[6:4] == 3'd5, a[6:4] == 3'd4, a[6:4] == 3'd3, a[6:4] == 3'd2, a[6:4] == 3'd1, a[6:4] == 3'd0};
  generate if (H == 96) begin : g assign h = {f[7:6], f[3:0]}; end else begin : g assign h = f; end endgenerate
  assign l = {a[3:0] == 4'd15, a[3:0] == 4'd14, a[3:0] == 4'd13, a[3:0] == 4'd12, a[3:0] == 4'd11, a[3:0] == 4'd10, a[3:0] == 4'd9, a[3:0] == 4'd8,
              a[3:0] == 4'd7, a[3:0] == 4'd6, a[3:0] == 4'd5, a[3:0] == 4'd4, a[3:0] == 4'd3, a[3:0] == 4'd2, a[3:0] == 4'd1, a[3:0] == 4'd0};
endmodule
module fb_dec #(parameter integer H = 128) (input wire [6:0] a, output wire [H-1:0] q);
  wire [15:0] l;
  wire [H/16-1:0] h;
  fb_dec2 #(.H(H)) d (.a(a), .l(l), .h(h));
  wire [127:0] m = {{16{h[H/16-1]}}, {16{h[H/16-2]}}, {16{h[5]}}, {16{h[4]}}, {16{h[3]}}, {16{h[2]}}, {16{h[1]}}, {16{h[0]}}} & {8{l}};
  assign q = m[H-1:0];
endmodule
// a word of a bank: ck is high in the second half of a cycle, en is steady then. RS = 0: without reset, for values that are always written before they are read
module fb_regw #(parameter integer W = 5, RS = 1, parameter [W-1:0] RV = 0) (input wire ck, input wire rstn, input wire en, input wire [W-1:0] d, output reg [W-1:0] q);
  wire g;
  esd_and1 u (.a(ck), .b(en), .y(g));
  wire r;
  generate
    if (RS) begin : g_r
      fb_fan #(.W(1)) f (.a(rstn), .x(r));
      always @(posedge g or negedge r) if (!r) q <= RV; else q <= d;
    end else begin : g_n
      assign r = 1'b1;
      always @(posedge g) q <= d;
    end
  endgenerate
endmodule
// one input of a tree: d (a sign and a size) times its weight, which is one of six lines or zero. The size of the product goes to p if the product is positive
// and to n if it is negative (NI: n inverted). Small products of both signs switch few bits that way: in two's complement a small negative number is nearly all ones.
// The lines count only while g is high, the second half of the tables' cycle, and are zero before and after: a weight or a value (Z) that is zero switches nothing
module fb_mul #(parameter integer W = 5, Z = 0, M = 3, NI = 0) (input wire g, input wire [W-1:0] d, input wire [2*M-1:0] l, output wire [W+M-3:0] p, output wire [W+M-3:0] n);
  localparam integer B = W + M - 2;                 // lines l: +1, -1, +2, -2 and with M = 3 also +4, -4
  wire o, s;
  wire [M-1:0] m;                                   // the sizes 1, 2, 4
`ifdef NEAT_SYNTH
  esd_and1 u (.a(g | M == 3), .b((|l) & (Z == 0 | (|d[W-2:0]))), .y(o));      // the big tree needs no pulse: its products are mostly zero anyway
`else
  esd_and1 u (.a(g), .b((|l) & (Z == 0 | (|d[W-2:0]))), .y(o));
`endif
  genvar i;
  generate for (i = 0; i < M; i = i + 1) begin : g_m esd_win2 w (.c(g), .g(o), .a(l[2*i]), .b(l[2*i+1]), .q(m[i])); end endgenerate
  esd_keep h (.c(g), .d(l[1] | l[3] | l[2*M-1] ? ~d[W-1] : d[W-1]), .q(s));       // the sign of the product
  wire [B+M-2:0] t = {{(M-1){1'b0}}, d[W-2:0], {(M-1){1'b0}}};
  wire [B-1:0] z;
  generate if (M == 3) begin : g_z assign z = ~((t[M-1 +: B] & {B{m[0]}}) | (t[M-2 +: B] & {B{m[1]}}) | (t[0 +: B] & {B{m[2]}})); end
  else begin : g_z assign z = ~((t[M-1 +: B] & {B{m[0]}}) | (t[M-2 +: B] & {B{m[1]}})); end endgenerate
  assign p = ~(z | {B{s}});
  assign n = NI ? z | {B{~s}} : ~(z | {B{~s}});
endmodule
// one of two lines is on, only while g is high; both are steady then. g is c, or stays low when the weight or the value is zero. The registers behind it take their values when g falls; the simulator keeps
// the line until the next pulse, so that they cannot see it fall too early (the cells have delays, the simulator has none)
module esd_win2 (input wire c, input wire g, input wire a, input wire b, output wire q);
`ifdef NEAT_SYNTH
  sky130_fd_sc_hd__o21a_1 u (.A1(a), .A2(b), .B1(g), .X(q));
`else
  reg r;
  always @(posedge c) r <= a | b;
  assign q = r;
`endif
endmodule
// a line that changes only while g is low: a plain wire in the cells, a memory in the simulator (see esd_win2)
module esd_keep (input wire c, input wire d, output wire q);
`ifdef NEAT_SYNTH
  assign q = d;
`else
  reg r;
  always @(posedge c) r <= d;
  assign q = r;
`endif
endmodule
// pulse g only while b is high; b changes while g is low
module esd_and1 (input wire a, input wire b, output wire y);
`ifdef NEAT_SYNTH
  sky130_fd_sc_hd__and2_0 u (.A(a), .B(b), .X(y));
`else
  assign y = a & b;
`endif
endmodule
// read-in weights: 96 rows of BW bits, written once, one row read per event
module fb_store #(parameter integer BW = 8, CE = 1, FN = 8) (       // CE: columns per clock gate
  input wire [4:0] clk, input wire we, input wire [9:0] wa, input wire [31:0] wd, input wire [6:0] ch, output wire [95:0] s, output wire [32*96*((BW + 31)/32)-1:0] m);
  genvar r;
  generate
    for (r = 0; r < 96; r = r + 1) begin : g_r assign s[r] = (ch == r); end
  endgenerate
  // written column by column: bit b of all 96 rows at once. The flip-flops of a column sit next to the gates that read it, so each clock gate
  // has its flip-flops close by, and the long lines through all columns are data, not clocks
  wire [96*BW-1:0] t;
  fb_mem #(.BW(96*CE), .N(BW/CE), .FN(FN)) u (.clk(clk), .we(we), .wa(wa), .wd(wd), .m(t));
  genvar b;
  generate
    for (r = 0; r < 96; r = r + 1) begin : g_m
      for (b = 0; b < 32*((BW + 31)/32); b = b + 1) begin : g_b
        if (b < BW) begin : g assign m[32*((BW + 31)/32)*r + b] = t[96*b + r]; end else begin : g assign m[32*((BW + 31)/32)*r + b] = 1'b0; end
      end
    end
  endgenerate
endmodule
// a copy of W lines for the gates of one place. The flow allows ten loads per cell and adds a weak and a strong buffer for every ten more; one buffer of the right size does the same
module fb_fan #(parameter integer W = 32) (input wire [W-1:0] a, output wire [W-1:0] x);
`ifdef NEAT_SYNTH
  genvar i;
  generate for (i = 0; i < W; i = i + 1) begin : g sky130_fd_sc_hd__buf_2 b (.A(a[i]), .X(x[i])); end endgenerate
`else
  assign x = a;
`endif
endmodule
// a copy that switches only while e is high; e changes with the layer
module fb_fang #(parameter integer W = 32) (input wire e, input wire [W-1:0] a, output wire [W-1:0] x);
`ifdef NEAT_SYNTH
  genvar i;
  wire [(W+7)/8-1:0] f;
  fb_fan #(.W((W+7)/8)) c (.a({((W+7)/8){e}}), .x(f));
  generate for (i = 0; i < W; i = i + 1) begin : g sky130_fd_sc_hd__and2_2 b (.A(a[i]), .B(f[i / 8]), .X(x[i])); end endgenerate
`else
  assign x = a & {W{e}};
`endif
endmodule
// the same with inverters, for the rows of the or tables: these are made of nand gates first, which drive their wires three times better than nor gates
module fb_fani #(parameter integer W = 32) (input wire [W-1:0] a, output wire [W-1:0] x);
`ifdef NEAT_SYNTH
  genvar i;
  generate for (i = 0; i < W; i = i + 1) begin : g sky130_fd_sc_hd__inv_2 b (.A(a[i]), .Y(x[i])); end endgenerate
`else
  assign x = a;                                     // the tables of the simulator take the rows as they are
`endif
endmodule
// a row line of the or tables, active low in the cells; B: with many loads
module fb_row #(parameter integer B = 0) (input wire a, input wire b, output wire x);
`ifdef NEAT_SYNTH
  generate if (B) begin : g sky130_fd_sc_hd__nand2_2 u (.A(a), .B(b), .Y(x)); end else begin : g sky130_fd_sc_hd__nand2_1 u (.A(a), .B(b), .Y(x)); end endgenerate
`else
  assign x = a & b;
`endif
endmodule
// N entries of BW bits. An entry is written at once: its words come in ascending order and wait in one register for all entries until the last one is there. That needs
// one clock gate per entry instead of one per word. The entries read the waiting words from a copy that changes at the falling edge, for hold
module fb_mem #(parameter integer BW = 8, N = 96, FN = 8) (       // FN: entries that share a copy of the data
  input wire [4:0] clk, input wire we, input wire [9:0] wa, input wire [31:0] wd, output wire [32*N*((BW + 31)/32)-1:0] m);
  localparam integer PW = (BW + 31) / 32;          // configuration words per entry
  wire [32*PW-1:0] d;
  assign d[32*(PW-1) +: 32] = wd;
  genvar r, i;
  generate
    for (i = 0; i < PW - 1; i = i + 1) begin : g_h
      reg [31:0] h_c, h;
      wire ck;
      esd_cg c (.clk(clk[4]), .en(we & (wa % PW == i)), .gclk(ck));
      always @(posedge ck) h_c <= wd;
      always @(negedge ck) h <= h_c;
      assign d[32*i +: 32] = h;
    end
    wire [32*PW*((N + FN - 1)/FN)-1:0] dc;
    for (r = 0; r < N; r = r + FN) begin : g_d fb_fan #(.W(32*PW)) f (.a(d), .x(dc[32*PW*(r/FN) +: 32*PW])); end
    for (r = 0; r < N; r = r + 1) begin : g_r
      fb_word #(.W(32*PW)) w (.clk(clk[(PW*r + PW - 1) % 4]), .en(we & (wa == PW*r + PW - 1)), .d(dc[32*PW*(r/FN) +: 32*PW]), .q(m[32*PW*r +: 32*PW]));
    end
  endgenerate
endmodule
module fb_word #(parameter integer W = 32) (input wire clk, input wire en, input wire [W-1:0] d, output reg [W-1:0] q);
  wire ck;
  esd_cg c (.clk(clk), .en(en), .gclk(ck));
  always @(posedge ck) q <= d;
endmodule
// one bit of the row that is read: or of N selected bits, three per cell, and of the row lines o whose bit is always one
module fb_read #(parameter integer N = 3, O = 1) (input wire [N-1:0] m, input wire [N-1:0] s, input wire [O-1:0] o, output wire q);
`ifdef NEAT_SYNTH
  localparam integer T = N / 3, R = N - 3 * T;
  wire [T:0] n;
  genvar i;
  generate
    for (i = 0; i < T; i = i + 1) begin : a
      sky130_fd_sc_hd__a222oi_1 c (.A1(m[3*i]), .A2(s[3*i]), .B1(m[3*i+1]), .B2(s[3*i+1]), .C1(m[3*i+2]), .C2(s[3*i+2]), .Y(n[i]));
    end
    if (R > 0) begin : r assign n[T] = ~|(m[N-1 -: R] & s[N-1 -: R]); end else begin : r assign n[T] = 1'b1; end
  endgenerate
  assign q = ~&{n, ~o};
`else
  assign q = |(m & s) | (|o);
`endif
endmodule
// a + b + c: full adders for the L bits of the signed operand b, half adders for the sign above them
module add_u #(parameter integer W = 8, L = 4) (input wire [W-1:0] a, input wire [L-1:0] b, input wire c, output wire [W-1:0] s);
  wire [L:0] k;
  assign k[0] = c;
  genvar i;
  generate
    for (i = 0; i < L; i = i + 1) begin : g_l esd_fa f (.a(a[i]), .b(b[i]), .c(k[i]), .s(s[i]), .k(k[i+1])); end
    if (W > L) begin : g_u
      wire [W-L:0] u, d;
      assign u[0] = k[L] & ~b[L-1];
      assign d[0] = ~k[L] & b[L-1];
      for (i = L; i < W; i = i + 1) begin : g_i
        assign s[i] = a[i] ^ (u[i-L] | d[i-L]);
        assign u[i-L+1] = u[i-L] & a[i];
        assign d[i-L+1] = d[i-L] & ~a[i];
      end
    end
  endgenerate
endmodule
module esd_fa (input wire a, input wire b, input wire c, output wire s, output wire k);
`ifdef NEAT_SYNTH
  sky130_fd_sc_hd__fa_1 fa (.A(a), .B(b), .CIN(c), .SUM(s), .COUT(k));
`else
  wire x = a ^ b;
  assign s = x ^ c;
  assign k = (a & b) | (x & c);
`endif
endmodule
// the word of d whose select bit is set
module pick #(parameter integer N = 32, W = 3) (input wire [N-1:0] s, input wire [N*W-1:0] d, output wire [W-1:0] q);
  genvar i, b;
  generate
    for (b = 0; b < W; b = b + 1) begin : g_b
      wire [N-1:0] x;
      for (i = 0; i < N; i = i + 1) begin : g_i
        assign x[i] = s[i] & d[W*i + b];
      end
      assign q[b] = |x;
    end
  endgenerate
endmodule
module esd_cg (input wire clk, input wire en, output wire gclk);
`ifdef NEAT_SYNTH
  sky130_fd_sc_hd__dlclkp_1 cell (.CLK(clk), .GATE(en), .GCLK(gclk));
`else
  reg en_l;
  always @(clk or en) if (!clk) en_l <= en;
  assign gclk = clk & en_l;
`endif
endmodule
`default_nettype wire
