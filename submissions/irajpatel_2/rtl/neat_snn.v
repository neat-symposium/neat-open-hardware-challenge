// Modified by IrajPatel from Mingyu Jeong's neat-decoder-v2 release (Apache-2.0), itself from doublemlabs' release:
// Nahata's read-out change added (the read-out weights are multiples of 2^NEAT_SNN_LZ; their low bits have no flip-flops).
// Modified for Spec 011 Track 11A (sub_11a): phase-split balanced-depth-2 sibling root dlclkp_1 clock partitioning
// (u_icg_core_ctrl for 15 control/code/spike/readout depth-2 ICGs and u_icg_core_nrn for 134 live neuron depth-2 ICGs,
// satisfying formal (P & E_i) => G => P), uniform depth-2 sequencer/FSM clock u_icg_fsm eliminating depth-1->depth-2 skew,
// N=8 hold-shielded banked depth-2 config ICGs on wr_clk, and explicit neat_hold silicon shields (Apache-2.0).
// Modified by Hyper Grey from MASIHA's Apache-2.0 release for per-neuron bounds under the unique event protocol.
`timescale 1ns/1ps
`include "neat_config.vh"
`ifndef NEAT_SNN_LZ
`define NEAT_SNN_LZ 0
`endif
`ifndef NEAT_ICG
`ifdef NEAT_SYNTH
  `define NEAT_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif
`endif
module neat_snn #(
  parameter integer H      = `NEAT_H,       // hidden neurons (a multiple of 16)
  parameter integer V_BITS = `NEAT_V_BITS,  // membrane width
  parameter integer TH_LOG = 8,             // firing threshold 2^TH_LOG = 256
  parameter integer R      = `NEAT_R,       // read-out integrators per axis
  parameter integer HP     = `NEAT_HP,      // output high-pass shift (0: none)
  parameter integer G      = `NEAT_GROUP,   // neurons per group (one recurrent network)
  parameter integer WB     = `NEAT_WB,      // width of the read-out weights W2 (2..15)
  parameter integer UNIQUE_BIN_EVENTS = 0   // the caller guarantees one event per electrode per bin
)(
  input  wire        clk,
  input  wire        reset,       // synchronous, active high
  input  wire        cfg_valid,
  output wire        cfg_ready,
  input  wire [15:0] cfg_addr,
  input  wire [31:0] cfg_data,
  input  wire        ev_valid,
  input  wire        ev_ok,       // the other part of the decoder is ready for the event too
  output wire        ev_ready,
  input  wire [6:0]  ev_ch,       // 0..95
  input  wire        tick,        // one-cycle pulse after the last event of the bin
  output wire        out_valid,   // one cycle per bin
  output wire [31:0] out_x,
  output wire [31:0] out_y,
  output wire        clk_req      // 0: the clock may be stopped
);
`ifdef NEAT_V_HI_SAFE
  localparam [H-1:0] POS_CLAMP_SAFE =
      (UNIQUE_BIN_EVENTS && H == `NEAT_H && V_BITS == `NEAT_V_BITS && TH_LOG == 8) ? `NEAT_V_HI_SAFE : {H{1'b0}};
`else
  localparam [H-1:0] POS_CLAMP_SAFE = {H{1'b0}};
`endif
  localparam integer NW  = H / 4;                                 // configuration words of the bias row (bytes)
  localparam integer NWW = H / 2;                                 // configuration words of one W2 row (two weights each)
  localparam integer NW2 = 2 * R * NWW;                           // configuration words of all W2 rows
  localparam integer NCW = NW + NW2;                              // configuration words in all
  localparam integer NG = (H + G - 1) / G;                        // groups
  localparam [2:0] S_IDLE = 3'd0, S_BIAS = 3'd1, S_LEAK = 3'd2, S_SPK = 3'd3, S_DONE = 3'd4;

  // ------------------------------------------------------------------ always-on domain (clk) & 2 phase-split root ICGs
  reg  [2:0]    state;              // written on depth-2 fsm_clk
  reg           row_q;              // written on depth-2 fsm_clk
  reg           bias_q;             // written on depth-2 fsm_clk
  reg           leak;               // written on depth-2 fsm_clk
  reg  [NG-1:0] rq;                 // written on depth-2 fsm_clk
  reg           en_r, tick_r;       // the two registers on the ungated clock
  wire          en_q, tick_q;
  neat_hold u_h_en   (.a(en_r),   .y(en_q));
  neat_hold u_h_tick (.a(tick_r), .y(tick_q));
  wire       tick_now  = tick | tick_q;
  wire       tick_take = (state == S_IDLE) & en_q & tick_now;
  wire       en_d = reset | ev_valid | tick | tick_q | (state != S_IDLE) | row_q;
  always @(posedge clk) begin
    en_r <= en_d;
    if (reset) tick_r <= 1'b0;
    else if (tick_take) tick_r <= 1'b0;
    else if (tick) tick_r <= 1'b1;
  end
  assign clk_req = en_d | en_q;

  // Hold shields for primary-input / depth-0 -> depth-2 crossings (N=6) and sibling depth-2 control -> depth-2 (N=4)
  wire       rst_q, tick_now_q;
  wire [6:0] ev_ch_q;
  neat_hold #(.N(6)) u_h_rst      (.a(reset),    .y(rst_q));
  neat_hold #(.N(6)) u_h_tick_now (.a(tick_now), .y(tick_now_q));
  genvar ge, gq;
  generate
    for (ge = 0; ge < 7; ge = ge + 1) begin : g_evch_hold
      neat_hold #(.N(6)) u_h_evch (.a(ev_ch[ge]), .y(ev_ch_q[ge]));
    end
  endgenerate

  wire [2:0]    state_dly;
  wire          bias_q_dly, leak_dly;
  wire [NG-1:0] rq_dly;
  neat_hold #(.N(4)) u_h_st0  (.a(state[0]), .y(state_dly[0]));
  neat_hold #(.N(4)) u_h_st1  (.a(state[1]), .y(state_dly[1]));
  neat_hold #(.N(4)) u_h_st2  (.a(state[2]), .y(state_dly[2]));
  neat_hold #(.N(4)) u_h_bias (.a(bias_q),   .y(bias_q_dly));
  neat_hold #(.N(4)) u_h_leak (.a(leak),     .y(leak_dly));
  generate for (gq = 0; gq < NG; gq = gq + 1) begin : g_rq_hold
    neat_hold #(.N(4)) u_h_rq (.a(rq[gq]), .y(rq_dly[gq]));
  end endgenerate

  // Sibling phase-split root dlclkp_1 clock gates satisfying exact propositional (en_q & E_i) => G => en_q:
  //   1. core_ctrl_clk: 15 depth-2 ICGs (u_icg_fsm, 2 g_codes.u_icg_r, 10 g_spk.u_icg_s, u_icg_o, g_hp.u_icg_hp)
  //   2. core_nrn_clk : 134 live neuron depth-2 ICGs (OFF during ev_take, tick_take, !any_spk, S_DONE, and release)
  wire core_ctrl_clk, core_nrn_clk;
  wire g_nrn_en = en_q & (rst_q | bias_q_dly | leak_dly | (|rq_dly));
  `NEAT_ICG(u_icg_core_ctrl, clk, en_q,     core_ctrl_clk)
  `NEAT_ICG(u_icg_core_nrn,  clk, g_nrn_en, core_nrn_clk)

  // ------------------------------------------------------------------ configuration: 2-level wr_clk subtree + N=8 shields
  assign cfg_ready = 1'b1;
  localparam integer NW_Q  = NW / 4;
  localparam integer NW_R  = NW % 4;
  localparam integer NW2_O = NW2 / 8;
  localparam integer NW2_R = NW2 % 8;
  wire wr_clk;
  `NEAT_ICG(u_icg_wr, clk, cfg_valid, wr_clk)
  wire [31:0] cfg_data_dly;
  wire [9:0]  cfg_addr_dly;
  genvar ga, gk;
  generate
    for (ga = 0; ga < 32; ga = ga + 1) begin : g_cd_hold
      neat_hold #(.N(8)) u_h_cd (.a(cfg_data[ga]), .y(cfg_data_dly[ga]));
    end
    for (ga = 0; ga < 10; ga = ga + 1) begin : g_ca_hold
      neat_hold #(.N(8)) u_h_ca (.a(cfg_addr[ga]), .y(cfg_addr_dly[ga]));
    end
  endgenerate
  reg [223:0] stg;
  always @(posedge wr_clk) stg <= {cfg_data_dly, stg[223:32]};
  wire [223:0] stg_dly;
  generate
    for (ga = 0; ga < 224; ga = ga + 1) begin : g_stg_hold
      if ((ga >= 128) || ((ga % 32) < WB) || (((ga % 32) >= 16) && ((ga % 32) < (16 + WB)))) begin : g_sh
        neat_hold #(.N(8)) u_h_stg (.a(stg[ga]), .y(stg_dly[ga]));
      end else begin : g_unused
        assign stg_dly[ga] = 1'b0;
      end
    end
  endgenerate
  wire [255:0] stg_full = {cfg_data_dly, stg_dly};
  wire [32*NCW-1:0] cfg;
  generate
    for (ga = 0; ga < NW_Q; ga = ga + 1) begin : g_bias_quad
      wire b_clk;
      `NEAT_ICG(u_icg_b, wr_clk, (cfg_addr_dly == 4 * ga + 3), b_clk)
      reg [127:0] wq;
      always @(posedge b_clk) wq <= stg_full[128 +: 128];
      assign cfg[128*ga +: 128] = wq;
    end
    if (NW_R > 0) begin : g_bias_rem
      wire b_rem_clk;
      `NEAT_ICG(u_icg_b_rem, wr_clk, (cfg_addr_dly == NW - 1), b_rem_clk)
      reg [32*NW_R-1:0] wq;
      always @(posedge b_rem_clk) wq <= stg_full[256 - 32*NW_R +: 32*NW_R];
      assign cfg[128*NW_Q +: 32*NW_R] = wq;
    end
    for (ga = 0; ga < NW2_O; ga = ga + 1) begin : g_w2_oct
      wire w2_clk;
      `NEAT_ICG(u_icg_w2, wr_clk, (cfg_addr_dly == NW + 8 * ga + 7), w2_clk)
      wire [16*WB-1:0] w2_d;
      reg  [16*WB-1:0] wq;
      for (gk = 0; gk < 8; gk = gk + 1) begin : g_pack
        assign w2_d[2*WB*gk +: 2*WB] = {stg_full[32*gk + 16 +: WB], stg_full[32*gk + 0 +: WB]};
        assign cfg[32*(NW + 8*ga + gk) +: 32] =
          {{(16-WB){1'b0}}, wq[2*WB*gk + WB +: WB], {(16-WB){1'b0}}, wq[2*WB*gk +: WB]};
      end
      always @(posedge w2_clk) wq <= w2_d;
    end
    if (NW2_R > 0) begin : g_w2_rem
      wire w2_rem_clk;
      `NEAT_ICG(u_icg_w2_rem, wr_clk, (cfg_addr_dly == NCW - 1), w2_rem_clk)
      wire [2*NW2_R*WB-1:0] w2_rem_d;
      reg  [2*NW2_R*WB-1:0] wq;
      for (gk = 0; gk < NW2_R; gk = gk + 1) begin : g_pack_rem
        localparam integer SSLOT = 8 - NW2_R + gk;
        assign w2_rem_d[2*WB*gk +: 2*WB] = {stg_full[32*SSLOT + 16 +: WB], stg_full[32*SSLOT + 0 +: WB]};
        assign cfg[32*(NW + 8*NW2_O + gk) +: 32] =
          {{(16-WB){1'b0}}, wq[2*WB*gk + WB +: WB], {(16-WB){1'b0}}, wq[2*WB*gk +: WB]};
      end
      always @(posedge w2_rem_clk) wq <= w2_rem_d;
    end
  endgenerate
  wire [8*H-1:0] cfg_b = cfg[8*H-1:0];

  // ------------------------------------------------------------------ control (uniform depth-2 fsm_clk behind core_ctrl_clk)
  reg  [H-1:0]  spk;                // spikes of this bin that are still to be served
  wire [H-1:0]  grant   = spk & (~spk + 1'b1);
  wire          any_spk = |spk;
  assign ev_ready = (state == S_IDLE) & en_q & ~tick_q;
  wire   ev_take  = ev_valid & ev_ready & ev_ok;
  wire   ev_take_q;
  neat_hold #(.N(6)) u_h_ev_take (.a(ev_take), .y(ev_take_q));
  wire   spk_take_c = (state == S_SPK) & any_spk;
  wire [NG-1:0] grant_g;
  generate for (gq = 0; gq < NG; gq = gq + 1) begin : g_gq
    assign grant_g[gq] = |grant[gq*G +: G];
  end endgenerate
  wire [NG-1:0] upd_f = {NG{ev_take_q}} | ({NG{spk_take_c}} & grant_g);
  wire fsm_en = rst_q | ev_take_q | tick_now_q | (state_dly != S_IDLE) | (|rq_dly);
  wire fsm_clk;
  `NEAT_ICG(u_icg_fsm, core_ctrl_clk, fsm_en, fsm_clk)
  always @(posedge fsm_clk) begin
    if (rst_q) begin
      state <= S_IDLE; row_q <= 1'b0; bias_q <= 1'b0; leak <= 1'b0; rq <= {NG{1'b0}};
    end else begin
      bias_q <= 1'b0; leak <= 1'b0;
      rq <= upd_f; row_q <= |upd_f;
      case (state)
        S_IDLE: if (tick_now_q) begin state <= S_BIAS; bias_q <= 1'b1; end
        S_BIAS: begin state <= S_LEAK; leak <= 1'b1; end
        S_LEAK: state <= S_SPK;
        S_SPK:  if (!any_spk) state <= S_DONE;
        S_DONE: state <= S_IDLE;
        default: state <= S_IDLE;
      endcase
    end
  end
  assign out_valid = (state == S_DONE);

  wire          spk_take = (state_dly == S_SPK) & any_spk;
  wire [NG-1:0] upd      = {NG{ev_take_q}} | ({NG{spk_take}} & grant_g);

  // ------------------------------------------------------------------ group row codes (depth-2 on core_ctrl_clk)
  localparam integer NL = 96 + G;
  localparam integer NA = (NL + 15) / 16;
  wire [NA-1:0] ra_ev;
  wire [15:0]   rb_ev;
  genvar ia, ib;
  generate for (ia = 0; ia < NA; ia = ia + 1) begin : g_event_high
    assign ra_ev[ia] = ({1'b0, ev_ch_q[6:4]} == ia);
  end endgenerate
  generate for (ib = 0; ib < 16; ib = ib + 1) begin : g_event_low
    assign rb_ev[ib] = (ev_ch_q[3:0] == ib);
  end endgenerate
  wire [NG*NA-1:0] ra_all;
  wire [NG*16-1:0] rb_all;
  genvar gc;
  generate for (gc = 0; gc < NG; gc = gc + 1) begin : g_codes
    reg  [NA-1:0] ra, ra_spk;
    reg  [15:0]   rb, rb_spk;
    integer k;
    always @* begin
      ra_spk = {NA{1'b0}}; rb_spk = 16'd0;
      for (k = 0; k < G; k = k + 1) begin
        if (grant[gc*G + k]) begin
          ra_spk[(96 + k) / 16] = 1'b1;
          rb_spk[(96 + k) % 16] = 1'b1;
        end
      end
    end
    wire r_clk;
    `NEAT_ICG(u_icg_r, core_ctrl_clk, rst_q | upd[gc], r_clk)
    always @(posedge r_clk) begin
      if (rst_q)          begin ra <= {NA{1'b0}}; rb <= 16'd0; end
      else if (ev_take_q) begin ra <= ra_ev;      rb <= rb_ev;  end
      else                begin ra <= ra_spk;     rb <= rb_spk; end
    end
    assign ra_all[gc*NA +: NA] = ra;
    assign rb_all[gc*16 +: 16] = rb;
  end endgenerate

  // ------------------------------------------------------------------ the neurons (depth-2 on core_nrn_clk)
  wire [8*H-1:0] w_rom;
  neat_rom u_rom (.ra(ra_all), .rb(rb_all), .w(w_rom));
  localparam [H-1:0] ACTIVE_NEURONS = `NEAT_LIVE;
  wire [H-1:0]  fire;
  genvar gg, gj, gb;
  generate
    for (gj = 0; gj < H; gj = gj + 1) begin : g_n
      reg  [V_BITS-1:0] v;
      wire [V_BITS-1:0] d;
      wire [V_BITS-1:0] vd;
      wire n_clk;
      if (ACTIVE_NEURONS[gj]) begin : live
`ifdef NEAT_SYNTH
      for (gb = 0; gb < V_BITS; gb = gb + 1) begin : g_dq
        sky130_fd_sc_hd__dlygate4sd3_1 u_dq (.A(v[gb]), .X(vd[gb]));
      end
`else
      assign vd = v;
`endif
      wire n_bnz = |cfg_b[8*gj +: 8];
      wire n_rnz = |w_rom[8*gj +: 8];
      wire n_vnz = |vd[V_BITS-1:`NEAT_K1(gj)];
      wire n_en  = rst_q | (leak_dly & n_vnz) | (bias_q_dly & n_bnz) | (rq_dly[gj / G] & n_rnz);
      neat_nrn #(.K1(`NEAT_K1(gj)), .V_BITS(V_BITS), .TH_LOG(TH_LOG),
                 .OMIT_POS_CLAMP(POS_CLAMP_SAFE[gj])) u_n (.v(vd), .wr(w_rom[8*gj +: 8]),
        .wb(cfg_b[8*gj +: 8]), .bias_q(bias_q_dly & n_bnz), .leak(leak_dly & n_vnz), .reset(rst_q), .d(d), .fire(fire[gj]));
      `NEAT_ICG(u_icg_n, core_nrn_clk, n_en, n_clk)
      always @(posedge n_clk) v <= d;
      end else begin : removed
        assign n_clk = 1'b0;
        assign d = {V_BITS{1'b0}};
        assign vd = {V_BITS{1'b0}};
        assign fire[gj] = 1'b0;
      end
    end
  endgenerate

  // ------------------------------------------------------------------ spikes and read-out (depth-2 on core_ctrl_clk)
  genvar gs;
  generate for (gs = 0; gs < H / 16; gs = gs + 1) begin : g_spk
    wire s_clk;
    `NEAT_ICG(u_icg_s, core_ctrl_clk, rst_q | leak_dly | (spk_take & (|grant[16*gs +: 16])), s_clk)
    always @(posedge s_clk) spk[16*gs +: 16] <= rst_q ? 16'd0 : leak_dly ? fire[16*gs +: 16] :
                                                (spk[16*gs +: 16] & ~grant[16*gs +: 16]);
  end endgenerate

  localparam integer YB = WB + 16;
  wire o_clk;
  `NEAT_ICG(u_icg_o, core_ctrl_clk, rst_q | leak_dly | spk_take, o_clk)
  wire [YB*R-1:0] yx_r, yy_r;
  genvar gr;
  generate for (gr = 0; gr < R; gr = gr + 1) begin : g_ro
    localparam integer KR = `NEAT_K2(gr);
    localparam integer OB = WB + 4 + KR;
    wire [16*H-1:0] cx = cfg[8*H + 16*H*(2*gr)     +: 16*H];
    wire [16*H-1:0] cy = cfg[8*H + 16*H*(2*gr + 1) +: 16*H];
    reg  [WB-1:0] wx, wy;
    localparam [WB-1:0] LZM = {WB{1'b1}} << `NEAT_SNN_LZ;
    integer k;
    always @* begin
      wx = {WB{1'b0}}; wy = {WB{1'b0}};
      for (k = 0; k < H; k = k + 1) begin
        wx = wx | (cx[16*k +: WB] & LZM & {WB{grant[k]}});
        wy = wy | (cy[16*k +: WB] & LZM & {WB{grant[k]}});
      end
    end
    reg  signed [OB-1:0] ox, oy;
    wire signed [OB:0] sx = {ox[OB-1], ox} + {{(OB-WB+1){wx[WB-1]}}, wx};
    wire signed [OB:0] sy = {oy[OB-1], oy} + {{(OB-WB+1){wy[WB-1]}}, wy};
    wire [OB-1:0] nx = (~sx[OB] & sx[OB-1]) ? {1'b0, {(OB-1){1'b1}}} :
                       (sx[OB] & ~sx[OB-1]) ? {1'b1, {(OB-1){1'b0}}} : sx[OB-1:0];
    wire [OB-1:0] ny = (~sy[OB] & sy[OB-1]) ? {1'b0, {(OB-1){1'b1}}} :
                       (sy[OB] & ~sy[OB-1]) ? {1'b1, {(OB-1){1'b0}}} : sy[OB-1:0];
    always @(posedge o_clk) begin
      if (rst_q)         begin ox <= {OB{1'b0}}; oy <= {OB{1'b0}}; end
      else if (leak_dly) begin ox <= ox - (ox >>> KR); oy <= oy - (oy >>> KR); end
      else               begin ox <= nx; oy <= ny; end
    end
    wire signed [OB-1:0] shx = ox >>> `NEAT_S2(gr);
    wire signed [OB-1:0] shy = oy >>> `NEAT_S2(gr);
    assign yx_r[YB*gr +: YB] = {{(YB-OB){shx[OB-1]}}, shx};
    assign yy_r[YB*gr +: YB] = {{(YB-OB){shy[OB-1]}}, shy};
  end endgenerate
  reg signed [YB-1:0] yx, yy;
  integer ir;
  always @* begin
    yx = {YB{1'b0}}; yy = {YB{1'b0}};
    for (ir = 0; ir < R; ir = ir + 1) begin
      yx = yx + $signed(yx_r[YB*ir +: YB]);
      yy = yy + $signed(yy_r[YB*ir +: YB]);
    end
  end
  // ------------------------------------------------------------------ output: optional high-pass (depth-2 on core_ctrl_clk)
  generate if (HP > 0) begin : g_hp
    reg  signed [YB+HP-1:0] lpx, lpy;
    wire signed [YB+HP-1:0] mx = lpx >>> HP;
    wire signed [YB+HP-1:0] my = lpy >>> HP;
    wire signed [YB:0] hx = {yx[YB-1], yx} - mx[YB:0];
    wire signed [YB:0] hy = {yy[YB-1], yy} - my[YB:0];
    wire hp_clk;
    `NEAT_ICG(u_icg_hp, core_ctrl_clk, rst_q | (state_dly == S_DONE), hp_clk)
    always @(posedge hp_clk) begin
      if (rst_q) begin lpx <= {(YB+HP){1'b0}}; lpy <= {(YB+HP){1'b0}}; end
      else begin
        lpx <= lpx + {{(HP-1){hx[YB]}}, hx};
        lpy <= lpy + {{(HP-1){hy[YB]}}, hy};
      end
    end
    assign out_x = {{(31-YB){hx[YB]}}, hx};
    assign out_y = {{(31-YB){hy[YB]}}, hy};
  end else begin : g_nohp
    assign out_x = {{(32-YB){yx[YB-1]}}, yx};
    assign out_y = {{(32-YB){yy[YB-1]}}, yy};
  end endgenerate
endmodule
