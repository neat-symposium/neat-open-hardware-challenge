// Modified by IrajPatel from Nahata's release (Apache-2.0): phase-split root clock gates for the register files. Each file's
// group gates hang off a sibling root gate that is open only in the pass that writes the file (enable implied by the
// core gate's), instead of off core_clk, so they no longer see every core cycle. Depth to the words stays 3.
// The accumulators' two layer gates k1/k2 hang off the root clock with the core gate's enable folded in: the unit
// flip-flops are 2 gates deep instead of 3 (equal to the control registers behind their gates).
`timescale 1ns/1ps
`include "neat_mem_config.vh"   // generated: geometry, shifts and constants of the memory network
`include "neat_mem2_config.vh"  // IrajPatel: the second network's constant read-out bits
// neat_mem: a small network with memory. 97 inputs -> P shared sums -> 4 leaky filters each -> H units (ReLU) ->
// H units with a leaky state and recurrent connections (ReLU) -> six read-out dot products.
// Additions and shifts only: every weight is 0, +-1, +-2 or +-4 times a power of two. The only multipliers are the six
// of the read-out.
//
// The interface, the activity-paced steps, the change-only updates and the registered one-hot row codes follow
// rtl/neat_fb.v (doublemlabs, after KS^2, Hyper Grey, MASIHA, smallwave and J.d'Arc; Apache-2.0).
// New here: input weights shared by the sessions (logic, no store), the memory layer, and a serial scan. A step looks at
// one value per cycle, so rounding, clamping and comparing exist once, and the two layers share their adders.
//
// The integer model is pipeline/mem_model.py. A step:
//   pass 1, one feature per cycle:  Z += (sum << 3) - (Z >>> k);  F = clamp(((Z >>> k) + off) >>> m);  a1 += W1 dF
//   pass 2, one unit per cycle:     h1 = clamp((a1 + B1) >>> M1);  a2 += (Wi dh1) << SI
//   pass U, one unit per cycle:     U += a2 + B2 - (U >>> k)                    k = 0 .. 3 = unit number mod 4
//   pass 3, one unit per cycle:     h = clamp((U >>> k) >>> M2, rounded);  a2 += (Wr dh) << SR;  u += V dh
//
// Configuration words: 0: the activity threshold (bits 7..0); 1 + j: the read-out bytes, byte 6 u + t of unit u,
// t = w0x, w0y, w4x, w4y, w7x, w7y.
`ifdef NEAT_SYNTH
  `define NEAT_MEM_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_MEM_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif

// N words, one read and written per cycle through a one-hot select; every word has its clock gate
module neat_mem_rf #(parameter integer N = 4, BITS = 6) (
  input  wire clk, reset, on, we,       // on: the pass that writes this file is running
  input  wire [N-1:0] sel,
  input  wire [BITS-1:0] d,
  output reg  [BITS-1:0] q
);
  reg  [BITS-1:0] w [0:N-1];
  wire [BITS-1:0] dr = d & {BITS{on & ~reset}};
  localparam integer NG = (N + 15) / 16;                  // two levels of clock gates: 16 words behind one
  wire [NG-1:0] cg;
  genvar g;
  generate for (g = 0; g < NG; g = g + 1) begin : g_c
    localparam integer W = (N - 16 * g < 16) ? N - 16 * g : 16;
    `NEAT_MEM_ICG(u_icg, clk, reset | (we & (|sel[16*g +: W])), cg[g])
  end endgenerate
  generate for (g = 0; g < N; g = g + 1) begin : g_w
    wire gclk;
    `NEAT_MEM_ICG(u_icg, cg[g/16], reset | (we & sel[g]), gclk)
    always @(posedge gclk) w[g] <= dr;
  end endgenerate
  integer n;
  always @* begin q = {BITS{1'b0}}; for (n = 0; n < N; n = n + 1) if (sel[n]) q = q | w[n]; end
endmodule

// IrajPatel: N one-bit flags, written one per cycle through a one-hot select (clock gates as neat_mem_rf), all readable
module neat_mem_flags #(parameter integer N = 4) (
  input  wire clk, reset, we,
  input  wire [N-1:0] sel,
  input  wire d,
  output wire [N-1:0] q
);
  localparam integer NG = (N + 15) / 16;
  wire [NG-1:0] cg;
  genvar g;
  generate for (g = 0; g < NG; g = g + 1) begin : g_c
    localparam integer W = (N - 16 * g < 16) ? N - 16 * g : 16;
    `NEAT_MEM_ICG(u_icg, clk, reset | (we & (|sel[16*g +: W])), cg[g])
  end endgenerate
  generate for (g = 0; g < N; g = g + 1) begin : g_w
    wire gclk; reg f;
    `NEAT_MEM_ICG(u_icg, cg[g/16], reset | (we & sel[g]), gclk)
    always @(posedge gclk) f <= d & ~reset;
    assign q[g] = f;
  end endgenerate
endmodule

// N pairs of accumulators with one adder per pair: a1 or a2 += code * change << shift. A unit is clocked
// only when it has a weight in this row, and its adder sees no change otherwise.
module neat_mem_acc #(parameter integer N = 96, AW1 = 13, AW2 = 11, DB = 6, SI = 0, SR = 0) (
  input  wire            clk, reset,
  input  wire            on,             // IrajPatel: the core gate's enable (clk is now the root clock)
  input  wire            lay1,           // the additions of layer 1 are running
  input  wire            go1, go2, go3,  // add this cycle: features to a1, h1 to a2, h to a2
  input  wire [3*N-1:0]  code,           // {sign, mag}: mag 0 -> 0, 1 -> 1, 2 -> 2, 3 -> 4
  input  wire            d_sign,
  input  wire [DB-1:0]   d_mag,
  output wire [AW1*N-1:0] a1,
  output wire [AW2*N-1:0] a2
);
  localparam integer AW = (AW1 > AW2) ? AW1 : AW2;
  wire [AW-1:0] m0 = {{(AW-DB){1'b0}}, d_mag};
  wire [AW-1:0] m = go1 ? m0 : go2 ? (m0 << SI) : (m0 << SR);
  wire go = go1 | go2 | go3;
  wire k1, k2;
  `NEAT_MEM_ICG(u_icg1, clk, on & (reset | go1), k1)
  `NEAT_MEM_ICG(u_icg2, clk, on & (reset | go2 | go3), k2)
  genvar i;
  generate for (i = 0; i < N; i = i + 1) begin : g_n
    wire c1, c2;
    wire [1:0] mg = code[3*i +: 2];
    wire hit = |mg;
    `NEAT_MEM_ICG(u_icg1, k1, reset | (go1 & hit), c1)
    `NEAT_MEM_ICG(u_icg2, k2, reset | ((go2 | go3) & hit), c2)
    wire neg = (code[3*i+2] ^ d_sign) & hit;
    wire [AW-1:0] t = (m & {AW{mg == 2'd1}}) | ({m[AW-2:0], 1'b0} & {AW{mg == 2'd2}}) | ({m[AW-3:0], 2'b00} & {AW{mg == 2'd3}});
    reg  [AW1-1:0] r1;                                    // one register per unit: a simulator is slow when many write slices of one vector
    reg  [AW2-1:0] r2;
    assign a1[AW1*i +: AW1] = r1;
    assign a2[AW2*i +: AW2] = r2;
    // the sum shows the register itself when nothing is added, so only the bits that an addition changes toggle
    wire [AW-1:0] s = lay1 ? {{(AW-AW1+1){r1[AW1-1]}}, r1[AW1-2:0]} : {{(AW-AW2+1){r2[AW2-1]}}, r2[AW2-2:0]};
    wire [AW-1:0] y = (s + (t ^ {AW{neg}}) + {{(AW-1){1'b0}}, neg}) & {AW{~reset}};
    always @(posedge c1) r1 <= y[AW1-1:0];
    always @(posedge c2) r2 <= y[AW2-1:0];
  end endgenerate
endmodule

`ifndef NEAT_MEM_CB
`define NEAT_MEM_CB 8
`endif
`ifdef NEAT_MEM_RCM
  `define NEAT_MEM_RCM_OR0 `NEAT_MEM_RCM
  `define NEAT_MEM_RCV_OR0 `NEAT_MEM_RCV
`else
  `define NEAT_MEM_RCM_OR0 0
  `define NEAT_MEM_RCV_OR0 0
`endif
`ifdef NEAT_MEM2_RCM
  `define NEAT_MEM2_RCM_OR0 `NEAT_MEM2_RCM
  `define NEAT_MEM2_RCV_OR0 `NEAT_MEM2_RCV
`else
  `define NEAT_MEM2_RCM_OR0 0
  `define NEAT_MEM2_RCV_OR0 0
`endif

module neat_mem #(
  parameter integer NIN = 96, P = `NEAT_MEM_P, H = `NEAT_MEM_H,
  parameter integer HB = `NEAT_MEM_HB,                  // bits of a signal, 0 .. 2^HB - 1; a feature has a sign as well
  parameter integer AIB = `NEAT_MEM_AIB, ZB = `NEAT_MEM_ZB, AW1 = `NEAT_MEM_AW1, AW2 = `NEAT_MEM_AW2,
  parameter integer M1 = `NEAT_MEM_M1, M2 = `NEAT_MEM_M2, SI = `NEAT_MEM_SI, SR = `NEAT_MEM_SR,
  parameter integer K0 = `NEAT_MEM_K0, K1 = `NEAT_MEM_K1, K2 = `NEAT_MEM_K2, K3 = `NEAT_MEM_K3,
  parameter integer UW = `NEAT_MEM_UW,
  parameter integer DB1 = `NEAT_MEM_DB1, DB2 = `NEAT_MEM_DB2, DB3 = `NEAT_MEM_DB3,  // smallest change that is sent on: features, layer 1, units with memory
  parameter integer NET = 0,                            // which network's weights: 0 or 1
  parameter integer CB = `NEAT_MEM_CB,                             // bits of a read-out code
  parameter integer UB = 24
)(
  input  wire            clk,
  input  wire            reset,
  input  wire            cfg_valid,
  output wire            cfg_ready,
  input  wire [15:0]     cfg_addr,
  input  wire [31:0]     cfg_data,
  input  wire            ev_valid,
  input  wire            ev_ok,
  output wire            ev_ready,
  input  wire [6:0]      ev_ch,
  input  wire            tick,
  output wire            out_valid,     // one cycle per bin
  output wire [6*UB-1:0] dots,          // low to high: u0x, u0y, u4x, u4y, u7x, u7y
  output wire            clk_req
);
  localparam integer F = 4 * P, FB = HB + 1;
  localparam integer CW = 6 * CB, NR = 1 + (CW * H + 31) / 32;
  localparam [3:0] S_IDLE = 0, S_P1 = 1, S_D1 = 2, S_P2 = 3, S_D2 = 4, S_PU = 5, S_P3 = 6, S_D3 = 7, S_J = 8;
  reg [3:0] st;
  integer n;
  reg  f_out, f_tick, rq_in, rq1, rq2, rq3;
  wire idle = (st == S_IDLE) & ~f_tick & ~f_out;

  // ---------------------------------------------------------------- always-on clock domain, as in rtl/neat_fb.v
  reg  en_r, tick_r;
  wire en_q, tick_q;                                      // the same a few ns later (hold, rtl/neat_hold.v)
  neat_hold u_h_en   (.a(en_r),   .y(en_q));
  neat_hold u_h_tick (.a(tick_r), .y(tick_q));
  wire start = idle & (tick | tick_q);
  wire en_d = reset | ev_valid | tick | tick_q | ~idle | rq_in;
  always @(posedge clk) begin
    en_r <= en_d;
    if (reset) tick_r <= 1'b0;
    else if (start & en_q) tick_r <= 1'b0;
    else if (tick) tick_r <= 1'b1;                        // latched until the core is clocked
  end
  assign clk_req = en_d | en_q;
  wire core_clk;
  `NEAT_MEM_ICG(u_icg_core, clk, en_q, core_clk)
  assign ev_ready = idle & en_q & ~(tick | tick_q);
  wire ev_take = ev_valid & ev_ready & ev_ok;

  // ---------------------------------------------------------------- configuration
  assign cfg_ready = 1'b1;
  reg [7:0] th;
  wire th_clk, cfg_clk;
  `NEAT_MEM_ICG(u_icg_cfg, clk, cfg_valid, cfg_clk)
  `NEAT_MEM_ICG(u_icg_th, cfg_clk, cfg_valid & (cfg_addr == 16'd0), th_clk)
  always @(posedge th_clk) th <= cfg_data[7:0];
  wire [32*(NR-1)-1:0] ro_w;
  // IrajPatel: read-out bits that are the same in the images of all three sessions are constants (pipeline/const_bits.py)
  localparam [32*(NR-1)-1:0] RCM = (NET == 0) ? `NEAT_MEM_RCM_OR0 : `NEAT_MEM2_RCM_OR0;
  localparam [32*(NR-1)-1:0] RCV = (NET == 0) ? `NEAT_MEM_RCV_OR0 : `NEAT_MEM2_RCV_OR0;
  genvar g, i, q;
  generate for (g = 0; g < NR - 1; g = g + 1) begin : g_ro
    reg [31:0] w;
    wire w_clk;
    `NEAT_MEM_ICG(u_icg_w, cfg_clk, cfg_valid & (cfg_addr == g + 1), w_clk)
    always @(posedge w_clk) w <= cfg_data;
    assign ro_w[32*g +: 32] = (w & ~RCM[32*g +: 32]) | (RCV[32*g +: 32] & RCM[32*g +: 32]);
  end endgenerate

  // ---------------------------------------------------------------- input sums, weights shared by the sessions
  reg  [6:0] ch_q;
  wire c_in_clk, a_in_clk, act_clk;
  `NEAT_MEM_ICG(u_icg_cin, core_clk, reset | ev_take | start, c_in_clk)
  always @(posedge c_in_clk) ch_q <= reset ? 7'd127 : start ? 7'd96 : ev_ch;
  wire [4*P-1:0] w_in;
  generate if (NET == 0) begin : g_rin neat_mem_rom_in u (.ch(ch_q), .w(w_in)); end
  else begin : g_rin neat_mem2_rom_in u (.ch(ch_q), .w(w_in)); end endgenerate
  reg  [7:0] act;
  wire step_now = (act >= th);
  `NEAT_MEM_ICG(u_icg_act, core_clk, reset | ev_take | (f_tick & step_now), act_clk)
  always @(posedge act_clk) act <= reset ? 8'd0 : f_tick ? act - th : act + {7'd0, ~&act};
  // the scan counter. In pass 1 it is {sum, filter}, in the others the unit
  localparam integer LP = $clog2(P);
  reg  [6:0] cnt;
  wire p1 = (st == S_P1), p2 = (st == S_P2), pu = (st == S_PU), p3 = (st == S_P3), pj = (st == S_J);
  // IrajPatel: pass 3 visits only the units whose output changed in pass U (flags written there), in rising order,
  // through a priority encoder; S_J finds the first one. The same sends in the same order, so the same sums.
  wire [H-1:0] pend;
  reg  [6:0] nxt; reg has_next;
  wire [6:0] cq = cnt & {7{p3}};
  always @* begin
    nxt = 7'd0; has_next = 1'b0;
    for (n = H - 1; n >= 0; n = n - 1) if (pend[n] & (p3 | pj) & (pj | (n > cq))) begin nxt = n; has_next = 1'b1; end
  end
  wire last = p1 ? (cnt == F - 1) : p3 ? ~has_next : (cnt == H - 1);
  wire scan = p1 | p2 | pu | p3 | pj;
  wire s_clk;
  `NEAT_MEM_ICG(u_icg_s, core_clk, reset | scan, s_clk)
  always @(posedge s_clk) cnt <= reset ? 7'd0 : (p3 | pj) ? (has_next ? nxt : 7'd0) : last ? 7'd0 : cnt + 7'd1;
  // phase roots of the register files: open in the core gate's cycles (en_q) of reset or of the pass that writes the file
  wire p1_clk, p2_clk, pu_clk, p3_clk;
  `NEAT_MEM_ICG(u_icg_rp1, clk, en_q & (reset | p1), p1_clk)
  `NEAT_MEM_ICG(u_icg_rp2, clk, en_q & (reset | p2), p2_clk)
  `NEAT_MEM_ICG(u_icg_rpu, clk, en_q & (reset | pu), pu_clk)
  `NEAT_MEM_ICG(u_icg_rp3, clk, en_q & (reset | p3), p3_clk)
  wire [1:0]    fj = cnt[1:0];
  wire [LP-1:0] fc = cnt[LP+1:2];
  `NEAT_MEM_ICG(u_icg_ain, core_clk, reset | rq_in | (p1 & last), a_in_clk)
  wire [AIB*P-1:0] acc_in;
  generate for (g = 0; g < P; g = g + 1) begin : g_in
    reg [AIB-1:0] a;
    always @(posedge a_in_clk) a <= (reset | p1) ? {AIB{1'b0}} : a + {{(AIB-4){w_in[4*g+3]}}, w_in[4*g +: 4]};
    assign acc_in[AIB*g +: AIB] = a;
  end endgenerate


  // ---------------------------------------------------------------- pass 1: the four filters of a sum, one feature per cycle
  wire [P-1:0] sel_c;
  generate for (g = 0; g < P; g = g + 1) begin : g_sc assign sel_c[g] = p1 & (fc == g); end endgenerate
  reg signed [AIB-1:0] x;
  always @* begin x = {AIB{1'b0}}; if (p1) for (n = 0; n < P; n = n + 1) if (sel_c[n]) x = x | acc_in[AIB*n +: AIB]; end
  wire signed [ZB-1:0] xi = $signed({x, 3'b000});         // sign-extended: the operand is signed
  wire signed [ZB+K0-1:0] z0, y0 = z0 - (z0 >>> K0) + xi;
  wire signed [ZB+K1-1:0] z1, y1 = z1 - (z1 >>> K1) + xi;
  wire signed [ZB+K2-1:0] z2, y2 = z2 - (z2 >>> K2) + xi;
  wire signed [ZB+K3-1:0] z3, y3 = z3 - (z3 >>> K3) + xi;
  neat_mem_rf #(.N(P), .BITS(4*ZB+K0+K1+K2+K3)) u_z (.clk(p1_clk), .reset(reset), .on(p1), .we(p1 & (fj == 2'd3)), .sel(sel_c), .d({y3, y2, y1, y0}), .q({z3, z2, z1, z0}));
  reg signed [ZB-1:0] s;
  always @* case (fj)
    2'd0: s = y0[K0 +: ZB];
    2'd1: s = y1[K1 +: ZB];
    2'd2: s = y2[K2 +: ZB];
    default: s = y3[K3 +: ZB];
  endcase
  // constants per feature and per unit: logic, written by mem_gen.py
  wire [6:0] row = p1 ? {{(5-LP){1'b0}}, fj, fc} : cnt;   // the row of the weight matrix
  wire signed [15:0] c_off, c_b1, c_b2;
  wire [3:0] c_m;
  generate if (NET == 0) begin : g_rc neat_mem_rom_c u (.n(row), .en(scan), .off(c_off), .m(c_m), .b1(c_b1), .b2(c_b2)); end
  else begin : g_rc neat_mem2_rom_c u (.n(row), .en(scan), .off(c_off), .m(c_m), .b1(c_b1), .b2(c_b2)); end endgenerate
  localparam signed [16:0] TOP = (1 << HB) - 1;
  wire signed [16:0] fv = ($signed({{(17-ZB){s[ZB-1]}}, s}) + c_off) >>> c_m;
  wire signed [FB-1:0] f_new = (fv > TOP) ? TOP[FB-1:0] : (fv < -TOP) ? (~TOP[FB-1:0] + 1'b1) : fv[FB-1:0];

  // ---------------------------------------------------------------- one-hot selects of the scan and the values last sent
  wire [F-1:0] sel_f; wire [H-1:0] sel_2, sel_u, sel_3;
  generate
    for (g = 0; g < F; g = g + 1) begin : g_sf assign sel_f[g] = p1 & (row == g); end
    for (g = 0; g < H; g = g + 1) begin : g_sh
      assign sel_2[g] = p2 & (row == g); assign sel_u[g] = (pu | p3) & (row == g); assign sel_3[g] = p3 & (row == g);
    end
  endgenerate
  wire send;                                              // this cycle's value has changed enough to be sent
  wire signed [FB-1:0] f_old;
  wire [HB-1:0] g_new, g_old, h_new, h_old;
  neat_mem_rf #(.N(F), .BITS(FB)) u_f (.clk(p1_clk), .reset(reset), .on(p1), .we(p1 & send), .sel(sel_f), .d(f_new), .q(f_old));
  neat_mem_rf #(.N(H), .BITS(HB)) u_g (.clk(p2_clk), .reset(reset), .on(p2), .we(p2 & send), .sel(sel_2), .d(g_new), .q(g_old));
  neat_mem_rf #(.N(H), .BITS(HB)) u_h (.clk(p3_clk), .reset(reset), .on(p3), .we(p3 & send), .sel(sel_u), .d(h_new), .q(h_old));

  // ---------------------------------------------------------------- the change, registered with its row code
  wire signed [FB-1:0] v_new = p1 ? f_new : p2 ? {1'b0, g_new} : {1'b0, h_new};
  wire signed [FB-1:0] v_old = p1 ? f_old : p2 ? {1'b0, g_old} : {1'b0, h_old};
  wire signed [FB:0] dv = {v_new[FB-1], v_new} - {v_old[FB-1], v_old};
  wire nz = |dv, big = nz & ~(dv == 1) & ~(&dv);          // big: moved by two or more
  assign send = (p1 & ((DB1 == 2) ? big : nz)) | (p2 & ((DB2 == 2) ? big : nz)) | (p3 & ((DB3 == 2) ? big : nz));
  reg [7:0] ra; reg [15:0] rb; reg ds; reg [FB-1:0] dm; reg [CW-1:0] v_ro, pw;
  always @* begin v_ro = {CW{1'b0}}; if (p3) for (n = 0; n < H; n = n + 1) if (sel_3[n]) v_ro = v_ro | ro_w[CW*n +: CW]; end
  wire r_clk, r3_clk;
  `NEAT_MEM_ICG(u_icg_r, core_clk, reset | send, r_clk)
  always @(posedge r_clk) begin
    ra <= reset ? 8'd0 : (8'd1 << row[6:4]); rb <= reset ? 16'd0 : (16'd1 << row[3:0]);
    ds <= reset ? 1'b0 : dv[FB]; dm <= reset ? {FB{1'b0}} : (dv[FB] ? (~dv[FB-1:0] + 1'b1) : dv[FB-1:0]);
  end
  `NEAT_MEM_ICG(u_icg_r3, core_clk, reset | (p3 & send), r3_clk)
  always @(posedge r3_clk) pw <= reset ? {CW{1'b0}} : v_ro;

  // ---------------------------------------------------------------- the weights and the accumulators of both layers
  localparam integer NA1 = (F + 15) / 16, NA2 = (H + 15) / 16;
  wire [3*H-1:0] code1, code2, code3;
  generate if (NET == 0) begin : g_rom
    neat_mem_rom_l1 u_r1 (.ra(ra[NA1-1:0] & {NA1{rq1}}), .rb(rb), .w(code1));
    neat_mem_rom_l2 u_r2 (.ra(ra[NA2-1:0] & {NA2{rq2}}), .rb(rb), .w(code2));
    neat_mem_rom_l3 u_r3 (.ra(ra[NA2-1:0] & {NA2{rq3}}), .rb(rb), .w(code3));
  end else begin : g_rom
    neat_mem2_rom_l1 u_r1 (.ra(ra[NA1-1:0] & {NA1{rq1}}), .rb(rb), .w(code1));
    neat_mem2_rom_l2 u_r2 (.ra(ra[NA2-1:0] & {NA2{rq2}}), .rb(rb), .w(code2));
    neat_mem2_rom_l3 u_r3 (.ra(ra[NA2-1:0] & {NA2{rq3}}), .rb(rb), .w(code3));
  end endgenerate
  wire [AW1*H-1:0] a1; wire [AW2*H-1:0] a2;
  neat_mem_acc #(.N(H), .AW1(AW1), .AW2(AW2), .DB(FB), .SI(SI), .SR(SR)) u_acc (
    .clk(clk), .reset(reset), .on(en_q), .lay1(p1 | (st == S_D1)), .go1(rq1), .go2(rq2), .go3(rq3), .code(code1 | code2 | code3), .d_sign(ds), .d_mag(dm), .a1(a1), .a2(a2));

  // ---------------------------------------------------------------- pass 2: the units of layer 1
  reg signed [AW1-1:0] a1s;
  always @* begin a1s = {AW1{1'b0}}; if (p2) for (n = 0; n < H; n = n + 1) if (sel_2[n]) a1s = a1s | a1[AW1*n +: AW1]; end
  wire signed [16:0] gv = ($signed({{(17-AW1){a1s[AW1-1]}}, a1s}) + c_b1) >>> M1;
  assign g_new = gv[16] ? {HB{1'b0}} : (gv > TOP) ? {HB{1'b1}} : gv[HB-1:0];

  // ---------------------------------------------------------------- pass U and pass 3: the units with memory
  reg signed [AW2-1:0] a2s;
  always @* begin a2s = {AW2{1'b0}}; if (pu) for (n = 0; n < H; n = n + 1) if (sel_u[n]) a2s = a2s | a2[AW2*n +: AW2]; end
  wire signed [UW-1:0] uq;
  wire signed [UW-1:0] us = uq >>> cnt[1:0];
  wire signed [UW-1:0] un = uq - us + $signed({{(UW-AW2){a2s[AW2-1]}}, a2s}) + $signed(c_b2[UW-1:0]);
  neat_mem_rf #(.N(H), .BITS(UW)) u_u (.clk(pu_clk), .reset(reset), .on(pu), .we(pu), .sel(sel_u), .d(un), .q(uq));
  wire signed [16:0] hr = $signed({{(17-UW){us[UW-1]}}, us}) + $signed(17'd1 << (M2 - 1));
  wire signed [16:0] hv = hr >>> M2;
  assign h_new = hr[16] ? {HB{1'b0}} : (hv > TOP) ? {HB{1'b1}} : hv[HB-1:0];
  // IrajPatel: in pass U, the output the unit will have in pass 3 (from the new state un), against the one last sent
  wire signed [UW-1:0] usn = un >>> cnt[1:0];
  wire signed [16:0] hrn = $signed({{(17-UW){usn[UW-1]}}, usn}) + $signed(17'd1 << (M2 - 1));
  wire signed [16:0] hvn = hrn >>> M2;
  wire [HB-1:0] h_pu = hrn[16] ? {HB{1'b0}} : (hvn > TOP) ? {HB{1'b1}} : hvn[HB-1:0];
  wire signed [HB:0] dvu = {1'b0, h_pu} - {1'b0, h_old};
  wire chg = pu & ((DB3 == 2) ? (|dvu & ~(dvu == 1) & ~(&dvu)) : |dvu);
  wire [H-1:0] sel_pu;
  generate for (g = 0; g < H; g = g + 1) begin : g_spu assign sel_pu[g] = pu & (row == g); end endgenerate
  neat_mem_flags #(.N(H)) u_pend (.clk(pu_clk), .reset(reset), .we(pu), .sel(sel_pu), .d(chg), .q(pend));

  // ---------------------------------------------------------------- read-out products of the changed units
  wire signed [FB:0] pd = ds ? -$signed({1'b0, dm}) : $signed({1'b0, dm});
  wire d_clk;
  localparam integer SB = UB - 8 + CB;
  `NEAT_MEM_ICG(u_icg_d, core_clk, reset | rq3, d_clk)
  generate for (g = 0; g < 6; g = g + 1) begin : g_dot
    wire signed [FB+CB:0] pr = $signed(pd & {(FB+1){rq3}}) * $signed(pw[CB*g +: CB]);
    reg  signed [SB-1:0] u;                               // codes of fewer than 8 bits: shifted back below
    always @(posedge d_clk) u <= reset ? {SB{1'b0}} : u + {{(SB-FB-CB-1){pr[FB+CB]}}, pr};
    assign dots[UB*g +: UB] = {u & {SB{st == S_IDLE}}} << (8 - CB);     // quiet for the read-out while a step runs
  end endgenerate

  // ---------------------------------------------------------------- control
  always @(posedge core_clk) begin
    if (reset) begin
      st <= S_IDLE; f_out <= 1'b0; f_tick <= 1'b0; rq_in <= 1'b0; rq1 <= 1'b0; rq2 <= 1'b0; rq3 <= 1'b0;
    end else begin
      rq_in <= ev_take | start; f_tick <= start; f_out <= (st == S_D3);
      rq1 <= p1 & send; rq2 <= p2 & send; rq3 <= p3 & send;
      case (st)
        S_IDLE: if (f_tick & step_now) st <= S_P1;        // the tick's row is added at this edge too
        S_P1:   if (last) st <= S_D1;
        S_D1:   st <= S_P2;                               // the last row is added at this edge
        S_P2:   if (last) st <= S_D2;
        S_D2:   st <= S_PU;
        S_PU:   if (last) st <= S_J;
        S_J:    st <= has_next ? S_P3 : S_D3;
        S_P3:   if (last) st <= S_D3;
        default: st <= S_IDLE;
      endcase
    end
  end
  assign out_valid = f_out | (f_tick & ~step_now);
endmodule
