// Modified by IrajPatel from Mingyu Jeong's neat-decoder-v2 release (Apache-2.0), itself from doublemlabs' release:
// Nahata's read-out change added (the read-out weights are multiples of 2^NEAT_FB_LZ; their low bits have no flip-flops).
// Modified for Spec 011 Track 11A (sub_11a): phase-split balanced-depth-2 sibling root dlclkp_1 clock partitioning
// (u_icg_core_ing, u_icg_core_filt, u_icg_core_nn satisfying formal (P & E_i) => G => P), uniform depth-2 sequencer/FSM
// clock u_icg_fsm eliminating depth-1->depth-2 skew, shifterless 14-bit nz-operand-isolated ternary neuron cones (47 cells,
// 2-bit {sign, nz} ROM codes, 4+10 split accumulators), N=8 hold-shielded banked depth-2 config ICGs, and SHARED_IN_DEC
// 7->97 input-channel decoder sharing (Apache-2.0).
// Built on doublemlabs's activity-paced hybrid release (Apache-2.0), KS^2, Hyper Grey, MASIHA, smallwave, and J.d'Arc.
`timescale 1ns/1ps
`include "neat_config.vh"
`ifndef NEAT_FB_LZ
`define NEAT_FB_LZ 0
`endif
`ifdef NEAT_SYNTH
  `define NEAT_FB_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_FB_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif

// Shifterless 14-bit nz-operand-isolated ternary adder cone:
// Represents acc_14b = acc_16b[15:2] (since all FB weights are in {-4, 0, +4} and acc_16b[1:0] === 2'b00).
// code = {sign, nz}: nz=0 -> +0 (d_mag and d_sign isolated at input AND gates, zero carry toggle);
// nz=1 -> +d_mag when (sign ^ d_sign) == 0, -d_mag when (sign ^ d_sign) == 1.
module neat_fb_nrn_cone #(parameter integer AW = 14, parameter integer DB = 8) (
  input  wire [AW-1:0] acc,
  input  wire [1:0]    code,
  input  wire          d_sign,
  input  wire [DB-1:0] d_mag,
  input  wire          reset,
  output wire [AW-1:0] d
);
  genvar b;
  generate
`ifdef NEAT_SYNTH
    if (AW == 14 && DB == 8) begin : g_net   // 47 cells (vs 62 cells in 3-bit barrel-shifter 16b cone)
      wire rst_n, sgn_xor, neg;
      wire [7:0]  m, t;
      wire [14:0] carry;
      wire [13:0] sum;
      sky130_fd_sc_hd__inv_1  u_rn  (.A(reset),   .Y(rst_n));
      sky130_fd_sc_hd__xor2_1 u_sx  (.A(code[1]), .B(d_sign),  .X(sgn_xor));
      sky130_fd_sc_hd__and2_1 u_neg (.A(code[0]), .B(sgn_xor), .X(neg));
      assign carry[0] = neg;
      for (b = 0; b < 8; b = b + 1) begin : g_lo
        sky130_fd_sc_hd__and2_1 u_iso (.A(code[0]), .B(d_mag[b]), .X(m[b]));
        sky130_fd_sc_hd__xor2_1 u_inv (.A(m[b]),    .B(neg),      .X(t[b]));
        sky130_fd_sc_hd__fa_1   u_add (.A(acc[b]),  .B(t[b]),     .CIN(carry[b]), .COUT(carry[b+1]), .SUM(sum[b]));
        sky130_fd_sc_hd__and2_1 u_clr (.A(sum[b]),  .B(rst_n),    .X(d[b]));
      end
      for (b = 8; b < 14; b = b + 1) begin : g_hi
        sky130_fd_sc_hd__fa_1   u_add (.A(acc[b]),  .B(neg),      .CIN(carry[b]), .COUT(carry[b+1]), .SUM(sum[b]));
        sky130_fd_sc_hd__and2_1 u_clr (.A(sum[b]),  .B(rst_n),    .X(d[b]));
      end
    end else begin : g_rtl
`else
    if (1) begin : g_rtl
`endif
      wire nz  = code[0];
      wire neg = nz & (code[1] ^ d_sign);
      wire [DB-1:0] m = {DB{nz}} & d_mag;
      wire [AW-1:0] t = {{(AW-DB){1'b0}}, m} ^ {AW{neg}};
      assign d = reset ? {AW{1'b0}} : acc + t + {{(AW-1){1'b0}}, neg};
    end
  endgenerate
endmodule

(* keep_hierarchy *)
module neat_fb_nrn #(parameter integer AW = 14, parameter integer DB = 8) (
  input  wire          clk,
  input  wire          reset,
  input  wire [1:0]    code,
  input  wire          d_sign,
  input  wire [DB-1:0] d_mag,
  output reg  [AW-1:0] acc
);
  wire [AW-1:0] d;
  neat_fb_nrn_cone #(.AW(AW), .DB(DB)) u_c (.acc(acc), .code(code), .d_sign(d_sign), .d_mag(d_mag), .reset(reset), .d(d));
  always @(posedge clk) acc <= d;
endmodule

// Split 14-bit accumulators (4 low bits on local depth-2 LGROUP=16 low_clk ICGs + 10 upper bits on depth-2 GROUP=4
// upper_clk ICGs, both driven by core_nn_clk for balanced CTS leaf depth).
module neat_fb_accumulators #(parameter integer N = 96, AW = 14, DB = 8, GROUP = 4, LGROUP = 16) (
  input  wire            clk,
  input  wire            rq,
  input  wire            reset,
  input  wire [2*N-1:0]  code,
  input  wire            d_sign,
  input  wire [DB-1:0]   d_mag,
  output wire [AW*N-1:0] acc
);
  genvar i, g, k, lg;
  generate
    if (AW == 14 && DB == 8) begin : g_split
      wire [14*N-1:0] next_acc;
      wire [N-1:0] crossing;
      wire force_upper = reset | (|d_mag[7:4]);
      wire low_en = reset | rq;
      for (lg = 0; lg < (N + LGROUP - 1) / LGROUP; lg = lg + 1) begin : g_low_grp
        localparam integer LFIRST = LGROUP * lg;
        localparam integer LWIDTH = ((N - LFIRST) < LGROUP) ? (N - LFIRST) : LGROUP;
        wire low_clk;
        `NEAT_FB_ICG(u_icg_low, clk, low_en, low_clk)
        for (i = LFIRST; i < LFIRST + LWIDTH; i = i + 1) begin : g_low
          reg [3:0] low;
          neat_fb_nrn_cone #(.AW(14), .DB(8)) u_c (
            .acc(acc[14*i +: 14]), .code(code[2*i +: 2]),
            .d_sign(d_sign), .d_mag(d_mag), .reset(reset), .d(next_acc[14*i +: 14]));
          assign crossing[i] = acc[14*i+4] ^ next_acc[14*i+4];
          always @(posedge low_clk) low <= next_acc[14*i +: 4];
          assign acc[14*i +: 4] = low;
        end
      end
      for (g = 0; g < (N + GROUP - 1) / GROUP; g = g + 1) begin : g_group
        localparam integer FIRST = GROUP * g, WIDTH = ((N - FIRST) < GROUP) ? (N - FIRST) : GROUP;
        wire upper_clk;
        wire enable_upper = reset | (rq & (force_upper | (|crossing[FIRST +: WIDTH])));
        `NEAT_FB_ICG(u_icg_upper, clk, enable_upper, upper_clk)
        for (k = FIRST; k < FIRST + WIDTH; k = k + 1) begin : g_high
          reg [9:0] high;
          always @(posedge upper_clk) high <= next_acc[14*k+4 +: 10];
          assign acc[14*k+4 +: 10] = high;
        end
      end
    end else begin : g_shared
      wire low_clk;
      `NEAT_FB_ICG(u_icg_low, clk, reset | rq, low_clk)
      for (i = 0; i < N; i = i + 1) begin : g_elem
        neat_fb_nrn #(.AW(AW), .DB(DB)) u_n (
          .clk(low_clk), .reset(reset), .code(code[2*i +: 2]),
          .d_sign(d_sign), .d_mag(d_mag), .acc(acc[AW*i +: AW]));
      end
    end
  endgenerate
endmodule

// One leaky running sum: n = z + drive - decay.
module neat_fb_step #(parameter integer W = 16, parameter integer ZB = 0) (
  input  wire [W-1:0] z, drive, decay,
  output wire [W-1:0] n
);
`ifdef NEAT_SYNTH
  wire [W-1:0] inverted = ~decay;
  wire [W-1:0] p;
  wire [W:0] c, r;
  assign c[0] = 1'b1;
  assign r[0] = 1'b0;
  genvar b;
  generate for (b = 0; b < W; b = b + 1) begin : g_bit
    if (b < ZB) begin : g_zero
      sky130_fd_sc_hd__ha_1 u_half (.A(z[b]), .B(inverted[b]), .SUM(p[b]), .COUT(c[b+1]));
    end else begin : g_add
      sky130_fd_sc_hd__fa_1 u_sum (.A(z[b]), .B(inverted[b]), .CIN(drive[b]), .SUM(p[b]), .COUT(c[b+1]));
    end
    sky130_fd_sc_hd__fa_1 u_carry (.A(p[b]), .B(c[b]), .CIN(r[b]), .SUM(n[b]), .COUT(r[b+1]));
  end endgenerate
`else
  assign n = z + drive - decay;
`endif
endmodule

// Four projection channels share one pair of fast stages and one set of slow stages, with depth-2 fast/slow ICGs on core_filt_clk.
(* keep_hierarchy *)
module neat_fb_quad #(
  parameter integer AIB = 12, SB = 14, XS = 4, FB = 8,
  parameter integer K0 = 2, K1 = 3, K2 = 2, K3 = 3, K4 = 5,
  parameter integer M0 = 5, M1 = 4, M2 = 4, M3 = 3
)(
  input  wire             clk,
  input  wire             filt,
  input  wire             reset,
  input  wire [1:0]       slot,
  input  wire             slow,
  input  wire [1:0]       slow_idx,
  input  wire [4*AIB-1:0] drive,
  output wire [16*FB-1:0] features
);
  localparam integer W0 = SB + K0, W1 = SB + K1, W2 = SB + K2, W3 = SB + K3, W4 = SB + K4;
  localparam integer FBITS = W0 + W1, SBITS = W2 + W3 + W4;
  function automatic [FB-1:0] q8;
    input signed [SB-1:0] s; input integer m;
    reg signed [31:0] t;
    begin
      t = (s + (1 <<< (m - 1))) >>> m;
      if (t > (1 <<< (FB - 1)) - 1) q8 = (1 <<< (FB - 1)) - 1;
      else if (t < -(1 <<< (FB - 1))) q8 = -(1 <<< (FB - 1));
      else q8 = t[FB-1:0];
    end
  endfunction
  wire [FBITS-1:0] fast_q [0:3];
  wire signed [W0-1:0] z0;
  wire signed [W1-1:0] z1;
  assign {z1, z0} = fast_q[slot];
  wire [AIB-1:0] x = drive[AIB*slot +: AIB];
  wire signed [W0-1:0] X = $signed(x) <<< XS;
  wire signed [W0-1:0] d0 = z0 >>> K0;
  wire signed [W0-1:0] n0;
  neat_fb_step #(.W(W0), .ZB(XS)) step0 (.z(z0), .drive(X), .decay(d0), .n(n0));
  wire signed [W1-1:0] v1 = $signed(n0[W0-1:K0]);
  wire signed [W1-1:0] d1 = z1 >>> K1;
  wire signed [W1-1:0] n1;
  neat_fb_step #(.W(W1)) step1 (.z(z1), .drive(v1), .decay(d1), .n(n1));
  wire [2*FB-1:0] fast_f = {q8($signed(n1[W1-1:K1]), M1), q8($signed(n0[W0-1:K0]), M0)};

  wire [SBITS-1:0] slow_q [0:3];
  wire [SBITS-1:0] slow_h;
  wire [SB-1:0] s1h;
  wire [3:0] pick = {4{slow}} & (4'd1 << slow_idx);
  assign slow_h = ({SBITS{pick[0]}} & slow_q[0]) | ({SBITS{pick[1]}} & slow_q[1]) |
                  ({SBITS{pick[2]}} & slow_q[2]) | ({SBITS{pick[3]}} & slow_q[3]);
  assign s1h = ({SB{pick[0]}} & fast_q[0][FBITS-1 -: SB]) | ({SB{pick[1]}} & fast_q[1][FBITS-1 -: SB]) |
               ({SB{pick[2]}} & fast_q[2][FBITS-1 -: SB]) | ({SB{pick[3]}} & fast_q[3][FBITS-1 -: SB]);
  wire signed [W2-1:0] z2;
  wire signed [W3-1:0] z3;
  wire signed [W4-1:0] z4;
  assign {z4, z3, z2} = slow_h;
  wire signed [W2-1:0] v2 = $signed(s1h);
  wire signed [W2-1:0] d2 = z2 >>> K2;
  wire signed [W2-1:0] n2;
  neat_fb_step #(.W(W2)) step2 (.z(z2), .drive(v2), .decay(d2), .n(n2));
  wire signed [W3-1:0] v3 = $signed(n2[W2-1:K2]);
  wire signed [W3-1:0] d3 = z3 >>> K3;
  wire signed [W3-1:0] n3;
  neat_fb_step #(.W(W3)) step3 (.z(z3), .drive(v3), .decay(d3), .n(n3));
  wire signed [W4-1:0] v4 = $signed(s1h);
  wire signed [W4-1:0] d4 = z4 >>> K4;
  wire signed [W4-1:0] n4;
  neat_fb_step #(.W(W4)) step4 (.z(z4), .drive(v4), .decay(d4), .n(n4));
  wire [2*FB-1:0] slow_f = {q8($signed(n4[W4-1:K4]), M3), q8($signed(n3[W3-1:K3]), M2)};

  genvar i;
  generate for (i = 0; i < 4; i = i + 1) begin : g_state
    wire fast_clk, slow_clk;
    `NEAT_FB_ICG(u_icg_fast, clk, reset | (filt & ~slow & (slot == i)), fast_clk)
    `NEAT_FB_ICG(u_icg_slow, clk, reset | (filt & pick[i]), slow_clk)
    reg [FBITS-1:0] fq;
    reg [SBITS-1:0] sq;
    reg [2*FB-1:0] ff, sf;
    always @(posedge fast_clk) begin
      fq <= reset ? {FBITS{1'b0}} : {n1, n0};
      ff <= reset ? {2*FB{1'b0}} : fast_f;
    end
    always @(posedge slow_clk) begin
      sq <= reset ? {SBITS{1'b0}} : {n4, n3, n2};
      sf <= reset ? {2*FB{1'b0}} : slow_f;
    end
    assign fast_q[i] = fq;
    assign slow_q[i] = sq;
    assign features[4*FB*i +: 4*FB] = {sf, ff};
  end endgenerate
endmodule

module neat_fb #(
  parameter integer BANK_B = 0,
  parameter integer USE_EXT_ROW_OH = 0,
  parameter integer NIN = 96, P = `NEAT_FB_P, H1 = `NEAT_FB_H1, H2 = `NEAT_FB_H2,
  parameter integer WB = 4,
  parameter integer AIB = `NEAT_FB_AIB, SB = `NEAT_FB_SB, XS = `NEAT_FB_XS, FB = 8,
  parameter integer LD = `NEAT_FB_LD, LE = `NEAT_FB_LE,
  parameter integer ACT0 = `NEAT_FB_ACT0,
  parameter integer AW1 = 14, AW2 = 14, HS = 2, HB = 7,
  parameter integer UB = 24,
  parameter integer DB0 = `NEAT_FB_DB0, DB1 = `NEAT_FB_DB1,
  parameter integer DB2 = `NEAT_FB_DB2, DB3 = `NEAT_FB_DB3
)(
  input  wire             clk,
  input  wire             reset,
  input  wire             cfg_valid,
  output wire             cfg_ready,
  input  wire [15:0]      cfg_addr,
  input  wire [31:0]      cfg_data,
  input  wire             ev_valid,
  input  wire             ev_ok,
  output wire             ev_ready,
  input  wire [6:0]       ev_ch,
  input  wire             tick,
  input  wire             peer_fb_idle,
  output wire             idle_out,
  input  wire [NIN:0]     ext_row_oh,
  output wire [NIN:0]     row_oh_out,
  output wire             out_valid,
  output wire [6*UB-1:0]  dots,
  output wire             clk_req
);
  localparam integer F = 4 * P;
  localparam integer NA1 = (F + 15) / 16, NA2 = (H1 + 15) / 16;
  localparam integer WPR = (P * WB + 31) / 32;
  localparam integer NR = NIN + 1;
  localparam integer NWI = NR * WPR;
  localparam integer NRO = (48 * H2 + 31) / 32;
  localparam integer NCW = NWI + NRO;
  localparam [2:0] F_IDLE = 0, F_FILT = 1, F_LD1 = 2, F_RUN1 = 3, F_CM1 = 4, F_RUN2 = 5, F_CM2 = 6, F_RUN3 = 7;
  localparam integer NH4 = 4, NH6 = 6, NH8 = 9, CAW = 10, NEVCH = 7, ZERO = 0;
  localparam B0 = 1'b0, B1 = 1'b1;

  reg  [2:0] st;
  reg        f_out;
  reg        f_tick;
  reg        rq_in, rq1, rq2, rq3;
  reg  [LE:0] turn;

  // ------------------------------------------------ always-on domain (clk) & 3 phase-split sibling root ICGs
  reg        en_r, tick_r;
  wire       en_q, tick_q;
  neat_hold #(.N(10)) u_h_en   (.a(en_r),   .y(en_q));
  neat_hold #(.N(8))  u_h_tick (.a(tick_r), .y(tick_q));
  wire       idle      = (st == F_IDLE) & ~f_out & ~f_tick;
  assign     idle_out  = idle;
  wire       tick_now  = tick | tick_q;
  wire       start     = idle & peer_fb_idle & tick_now;
  wire       tick_take = start & en_q;
  wire       en_d      = reset | ev_valid | tick | tick_q | ~idle | rq_in;
  always @(posedge clk) begin
    en_r <= en_d;
    if (reset) tick_r <= B0;
    else if (tick_take) tick_r <= B0;
    else if (tick) tick_r <= B1;
  end
  assign clk_req = en_d | en_q;

  // Hold shields for primary-input / depth-0 -> depth-2 (N=6) and sibling depth-2 control -> depth-2 (N=4)
  wire       rst_q, start_dly;
  neat_hold #(.N(NH6)) u_h_rst   (.a(reset), .y(rst_q));
  neat_hold #(.N(NH6)) u_h_start (.a(start), .y(start_dly));
  wire [2:0] st_dly;
  wire       f_out_dly, f_tick_dly, rq_in_dly, rq1_dly, rq2_dly, rq3_dly;
  wire [LE:0] turn_dly;
  neat_hold #(.N(NH4)) u_h_st0   (.a(st[0]),  .y(st_dly[0]));
  neat_hold #(.N(NH4)) u_h_st1   (.a(st[1]),  .y(st_dly[1]));
  neat_hold #(.N(NH4)) u_h_st2   (.a(st[2]),  .y(st_dly[2]));
  neat_hold #(.N(NH4)) u_h_fout  (.a(f_out),  .y(f_out_dly));
  neat_hold #(.N(NH4)) u_h_ftick (.a(f_tick), .y(f_tick_dly));
  neat_hold #(.N(NH4)) u_h_rqin  (.a(rq_in),  .y(rq_in_dly));
  neat_hold #(.N(NH4)) u_h_rq1   (.a(rq1),    .y(rq1_dly));
  neat_hold #(.N(NH4)) u_h_rq2   (.a(rq2),    .y(rq2_dly));
  neat_hold #(.N(NH4)) u_h_rq3   (.a(rq3),    .y(rq3_dly));
  genvar gt_h;
  generate
    for (gt_h = 0; gt_h <= LE; gt_h = gt_h + 1) begin : g_turn_hold
      neat_hold #(.N(NH4)) u_h_turn (.a(turn[gt_h]), .y(turn_dly[gt_h]));
    end
  endgenerate

  // Sibling phase-split root dlclkp_1 clock gates satisfying exact propositional (en_q & E_i) => G => en_q:
  //   1. core_ing_clk : 4/3 depth-2 ICGs (u_icg_fsm, u_icg_cin, u_icg_act, u_icg_ain)
  //   2. core_filt_clk: 61 depth-2 ICGs (u_icg_f, 40 u_quad filter ICGs, 20 u_ft_snapshot ICGs; active only in F_FILT & F_CM1)
  //   3. core_nn_clk  : 84 depth-2 ICGs (6 pend, L1, L2, and readout ICGs; completely OFF on non-step bins & event ingestion)
  wire core_ing_clk, core_filt_clk, core_nn_clk;
  wire g_filt_en = en_q & (rst_q | (st_dly == F_FILT) | (st_dly == F_CM1));
  wire g_nn_en   = en_q & (rst_q | st_dly[2] | st_dly[1] | rq1_dly | rq2_dly | rq3_dly | f_out_dly);
  `NEAT_FB_ICG(u_icg_core_ing,  clk, en_q,      core_ing_clk)
  `NEAT_FB_ICG(u_icg_core_filt, clk, g_filt_en, core_filt_clk)
  `NEAT_FB_ICG(u_icg_core_nn,   clk, g_nn_en,   core_nn_clk)

  // ------------------------------------------------ configuration: 2-level wr_clk subtree + N=8 shields
  localparam integer WW    = 32;
  localparam integer STG_W = (2 * WPR - 1 > 3) ? (2 * WPR - 1) : 3;
  localparam integer NPAIR = NR / 2;
  localparam integer LO0   = WW * (STG_W + 1 - 2 * WPR);
  localparam integer LO1   = WW * (STG_W + 1 - WPR);
  localparam integer NRO_Q = NRO / 4;
  localparam integer NRO_R = NRO % 4;
  localparam integer LORO4 = WW * (STG_W - 3);
  assign cfg_ready = 1'b1;
  wire wr_clk;
  `NEAT_FB_ICG(u_icg_wr, clk, cfg_valid, wr_clk)
  wire [31:0] cfg_data_dly;
  wire [9:0]  cfg_addr_dly;
  reg  [WW*STG_W-1:0] stg;
  always @(posedge wr_clk) stg <= {cfg_data_dly, stg[WW*STG_W-1:WW]};
  wire [WW*STG_W-1:0] stg_dly;
  genvar ga;
  generate
    for (ga = 0; ga < WW * STG_W; ga = ga + 1) begin : g_stg_hold
      neat_hold #(.N(NH8)) u_h_stg (.a(stg[ga]), .y(stg_dly[ga]));
      if (ga < WW) begin : g_cd_hold
        neat_hold #(.N(NH8)) u_h_cd (.a(cfg_data[ga]), .y(cfg_data_dly[ga]));
      end
      if (ga < CAW) begin : g_ca_hold
        neat_hold #(.N(NH8)) u_h_ca (.a(cfg_addr[ga]), .y(cfg_addr_dly[ga]));
      end
    end
  endgenerate
  wire [WW*(STG_W+1)-1:0] stg_full = {cfg_data_dly, stg_dly};
  wire [P*WB-1:0] row_q [0:NR-1];
  // IrajPatel: bits of the loadable parameters that are the same in the images of all three sessions are constants
  // (pipeline/const_bits.py); their flip-flops still load but nothing reads them, so the synthesis removes them
`ifdef NEAT_FB_WCM
  localparam [NR*P*WB-1:0] WCM = `NEAT_FB_WCM, WCV = `NEAT_FB_WCV;
  localparam [NRO*WW-1:0]  RCM = `NEAT_FB_RCM, RCV = `NEAT_FB_RCV;
`else
  localparam [NR*P*WB-1:0] WCM = 0, WCV = 0;
  localparam [NRO*WW-1:0]  RCM = 0, RCV = 0;
`endif
  reg  [7:0] th;
  generate
    for (ga = 0; ga < NPAIR; ga = ga + 1) begin : g_row_pair
      wire rp_clk;
      `NEAT_FB_ICG(u_icg_rp, wr_clk, (cfg_addr_dly == 2 * WPR * ga + 2 * WPR - 1), rp_clk)
      reg [2*P*WB-1:0] rq;
      always @(posedge rp_clk) rq <= {stg_full[LO1 +: P*WB], stg_full[LO0 +: P*WB]};
      assign row_q[2*ga]     = (rq[0    +: P*WB] & ~WCM[P*WB*(2*ga) +: P*WB]) | (WCV[P*WB*(2*ga) +: P*WB] & WCM[P*WB*(2*ga) +: P*WB]);
      assign row_q[2*ga + 1] = (rq[P*WB +: P*WB] & ~WCM[P*WB*(2*ga+1) +: P*WB]) | (WCV[P*WB*(2*ga+1) +: P*WB] & WCM[P*WB*(2*ga+1) +: P*WB]);
    end
    if (NR % 2 != 0) begin : g_row_odd
      wire rodd_clk;
      `NEAT_FB_ICG(u_icg_rodd, wr_clk, (cfg_addr_dly == NWI - 1), rodd_clk)
      reg [P*WB-1:0] rq;
      always @(posedge rodd_clk) begin
        rq <= stg_full[LO1 +: P*WB];
        th <= stg_full[LO1 + P*WB +: 8];
      end
      assign row_q[NR - 1] = (rq & ~WCM[P*WB*(NR-1) +: P*WB]) | (WCV[P*WB*(NR-1) +: P*WB] & WCM[P*WB*(NR-1) +: P*WB]);
    end
  endgenerate
  wire [WW*NRO-1:0] cfg_ro;
  generate
    for (ga = 0; ga < NRO_Q; ga = ga + 1) begin : g_ro_quad
      wire ro_clk;
      `NEAT_FB_ICG(u_icg_ro, wr_clk, (cfg_addr_dly == NWI + 4 * ga + 3), ro_clk)
      reg [4*WW-1:0] wq;
      always @(posedge ro_clk) wq <= stg_full[LORO4 +: 4*WW];
      assign cfg_ro[4*WW*ga +: 4*WW] = wq;
    end
    if (NRO_R > 0) begin : g_ro_rem
      localparam integer LOROR = WW * (STG_W + 1 - NRO_R);
      wire ro_rem_clk;
      `NEAT_FB_ICG(u_icg_ro_rem, wr_clk, (cfg_addr_dly == NCW - 1), ro_rem_clk)
      reg [WW*NRO_R-1:0] wq;
      always @(posedge ro_rem_clk) wq <= stg_full[LOROR +: WW*NRO_R];
      assign cfg_ro[4*WW*NRO_Q +: WW*NRO_R] = wq;
    end
  endgenerate
  wire [WW*NRO-1:0] cfg_rc = (cfg_ro & ~RCM) | (RCV & RCM);
  wire [H2*48-1:0] ro_w = cfg_rc[0 +: H2*48];

  // ------------------------------------------------ input projection & activity-paced counter (core_ing_clk)
  assign ev_ready = idle & en_q & ~tick_q;
  wire   ev_take  = ev_valid & ev_ready & ev_ok;
  wire   ev_take_q;
  neat_hold #(.N(NH6)) u_h_ev_take (.a(ev_take), .y(ev_take_q));

  wire [NR-1:0] row_oh;
  generate
    if (USE_EXT_ROW_OH != 0) begin : g_ext_dec
      assign row_oh     = ext_row_oh;
      assign row_oh_out = {NR{1'b0}};
    end else begin : g_loc_dec
      wire [6:0] ev_ch_q;
      wire       c_in_clk;
      for (ga = 0; ga < NEVCH; ga = ga + 1) begin : g_evch_hold
        neat_hold #(.N(NH6)) u_h_evch (.a(ev_ch[ga]), .y(ev_ch_q[ga]));
      end
      reg [6:0] ch_q;
      `NEAT_FB_ICG(u_icg_cin, core_ing_clk, rst_q | ev_take_q | start_dly, c_in_clk)
      always @(posedge c_in_clk) ch_q <= rst_q ? 7'd127 : start_dly ? NIN : ev_ch_q;
      for (ga = 0; ga < NR; ga = ga + 1) begin : g_oh
        assign row_oh[ga] = (ch_q == ga);
      end
      assign row_oh_out = row_oh;
    end
  endgenerate

  reg [P*WB-1:0] w_in;
  integer ir;
  always @* begin
    w_in = {(P*WB){1'b0}};
    for (ir = 0; ir < NR; ir = ir + 1) begin
      w_in = w_in | (row_q[ir] & {(P*WB){row_oh[ir]}});
    end
  end

  wire [P*WB-1:0] w_in_dly;
  generate
    for (ga = 0; ga < P * WB; ga = ga + 1) begin : g_win_hold
      neat_hold #(.N(NH6)) u_h_win (.a(w_in[ga]), .y(w_in_dly[ga]));
    end
  endgenerate

  localparam integer SLOTS = 4 + (4 >> LE);
  wire [7:0] th_dly;
  generate
    for (ga = 0; ga < 8; ga = ga + 1) begin : g_th_hold
      neat_hold #(.N(NH8)) u_h_th (.a(th[ga]), .y(th_dly[ga]));
    end
  endgenerate
  reg [7:0] act;
  wire step_now = (act >= th_dly);
  wire act_clk;
  `NEAT_FB_ICG(u_icg_act, core_ing_clk, rst_q | ev_take_q | (f_tick_dly & step_now), act_clk)
  always @(posedge act_clk)
    act <= rst_q ? (BANK_B ? ACT0 : ZERO) : f_tick_dly ? act - th_dly : act + {7'd0, ~&act};

  reg [2:0] slot;
  wire filt_c      = (st == F_FILT);
  wire last_slot_c = filt_c & (slot == SLOTS - 1);
  wire last_slot_c_dly;
  neat_hold #(.N(NH4)) u_h_last_slot_c (.a(last_slot_c), .y(last_slot_c_dly));
  wire filt        = (st_dly == F_FILT);
  wire slow        = filt & slot[2];
  wire [1:0] slow_idx;
  generate
    if (LE >= 2) assign slow_idx = turn_dly[1:0];
    else if (LE == 1) assign slow_idx = {slot[0], turn_dly[0]};
    else assign slow_idx = slot[1:0];
  endgenerate
  wire last_slot = filt & (slot == SLOTS - 1);
  wire last_slot_ain_dly;
  neat_hold #(.N(NH4)) u_h_last_slot_ain (.a(last_slot), .y(last_slot_ain_dly));
  localparam integer AIN_G = 2;
  wire a_in_en = rst_q | rq_in_dly | last_slot_ain_dly;
  wire [AIB*P-1:0] x_iso;
  genvar gc, gg_a;
  generate for (gg_a = 0; gg_a < (P + AIN_G - 1) / AIN_G; gg_a = gg_a + 1) begin : g_ain_p
    localparam integer AFIRST = AIN_G * gg_a;
    localparam integer AWIDTH = ((P - AFIRST) < AIN_G) ? (P - AFIRST) : AIN_G;
    wire a_in_clk;
    `NEAT_FB_ICG(u_icg_ain, core_ing_clk, a_in_en, a_in_clk)
    for (gc = AFIRST; gc < AFIRST + AWIDTH; gc = gc + 1) begin : g_in
      reg [AIB-1:0] a;
      always @(posedge a_in_clk)
        a <= (rst_q | filt) ? {AIB{1'b0}} : a + {{(AIB-WB){w_in_dly[WB*gc+WB-1]}}, w_in_dly[WB*gc +: WB]};
      assign x_iso[AIB*gc +: AIB] = a & {AIB{filt & ~slot[2]}};
    end
  end endgenerate

  // ------------------------------------------------ filter stages & feature snapshot (core_filt_clk)
  wire f_clk;
  `NEAT_FB_ICG(u_icg_f, core_filt_clk, rst_q | filt, f_clk)
  always @(posedge f_clk) slot <= (rst_q | last_slot) ? 3'd0 : slot + 3'd1;
  wire [FB*F-1:0] fq;
  genvar row, tap;
  generate for (gc = 0; gc < P / 4; gc = gc + 1) begin : g_fch
    wire [16*FB-1:0] values;
    neat_fb_quad #(
      .AIB(AIB), .SB(SB), .XS(XS), .FB(FB),
      .K0(3 - LD), .K1(4 - LD), .K2(5 - LD - LE), .K3(6 - LD - LE), .K4(8 - LD - LE),
      .M0(XS + LD), .M1(XS + LD - 1), .M2(XS + LD - 1), .M3(XS + LD - 2)
    ) u_quad (
      .clk(core_filt_clk), .filt(filt), .reset(rst_q), .slot(slot[1:0]), .slow(slow), .slow_idx(slow_idx),
      .drive(x_iso[4*AIB*gc +: 4*AIB]), .features(values));
    for (row = 0; row < 4; row = row + 1) begin : g_row
      for (tap = 0; tap < 4; tap = tap + 1) begin : g_feature
        assign fq[FB*(tap*P+4*gc+row) +: FB] = values[FB*(4*row+tap) +: FB];
      end
    end
  end endgenerate

  wire [FB*F-1:0] ft;
  wire [FB*F-1:0] ft_d;
  wire [F-1:0] nz_f;
  neat_fb_snapshot #(.N(F), .BITS(FB)) u_ft_snapshot (
    .clk(core_filt_clk), .reset(rst_q), .commit(st_dly == F_CM1), .changed(nz_f), .value(ft_d), .snapshot(ft));
  genvar gj;
  generate for (gj = 0; gj < F; gj = gj + 1) begin : g_nzf
    localparam integer DBN = (gj < P) ? DB0 : (gj < 2 * P) ? DB1 : (gj < 3 * P) ? DB2 : DB3;
    if (DBN > 1) begin : g_db
      wire signed [FB:0] dj = $signed({fq[FB*gj+FB-1], fq[FB*gj +: FB]}) - $signed({ft[FB*gj+FB-1], ft[FB*gj +: FB]});
      assign nz_f[gj] = (dj >= DBN) | (dj <= -DBN);
      assign ft_d[FB*gj +: FB] = nz_f[gj] ? fq[FB*gj +: FB] : ft[FB*gj +: FB];
    end else begin : g_all
      assign nz_f[gj] = (fq[FB*gj +: FB] != ft[FB*gj +: FB]);
      assign ft_d[FB*gj +: FB] = fq[FB*gj +: FB];
    end
  end endgenerate

  // ------------------------------------------------ shared pending mask (6 blocks of 16, depth 2 on core_nn_clk)
  localparam integer NP = (H1 > F ? H1 : F);
  localparam integer NPB = (NP + 15) / 16;
  reg  [NP-1:0] pend;
  wire [NP-1:0] grant = pend & (~pend + 1'b1);
  wire          any   = |pend;
  wire run1_c = (st == F_RUN1), run2_c = (st == F_RUN2), run3_c = (st == F_RUN3);
  wire run1   = (st_dly == F_RUN1), run2 = (st_dly == F_RUN2), run3 = (st_dly == F_RUN3);
  wire take   = (run1 | run2 | run3) & any;
  wire [H1-1:0] nz_h1;
  wire [H2-1:0] nz_h2;
  wire [NP-1:0] pend_ld = (st_dly == F_LD1) ? {{(NP-F){1'b0}}, nz_f} : (st_dly == F_CM1) ? {{(NP-H1){1'b0}}, nz_h1} :
                                                                         {{(NP-H2){1'b0}}, nz_h2};
  wire ld = (st_dly == F_LD1) | (st_dly == F_CM1) | (st_dly == F_CM2);
  genvar gp;
  generate for (gp = 0; gp < NPB; gp = gp + 1) begin : g_pend
    localparam integer LO = 16 * gp, W = (NP - LO < 16) ? NP - LO : 16;
    wire p_clk;
    `NEAT_FB_ICG(u_icg_p, core_nn_clk, rst_q | ld | (take & (|grant[LO +: W])), p_clk)
    always @(posedge p_clk) pend[LO +: W] <= rst_q ? {W{1'b0}} : ld ? pend_ld[LO +: W] : (pend[LO +: W] & ~grant[LO +: W]);
  end endgenerate

  // ------------------------------------------------ L1 & L2 2-bit ternary ROMs + 14-bit accumulators (core_nn_clk)
  wire [F-1:0] g1 = grant[F-1:0] & {F{run1}};
  reg  [FB-1:0] sf, st_;
  integer i;
  always @* begin
    sf = {FB{1'b0}}; st_ = {FB{1'b0}};
    for (i = 0; i < F; i = i + 1) begin
      sf  = sf  | (fq[FB*i +: FB] & {FB{g1[i]}});
      st_ = st_ | (ft[FB*i +: FB] & {FB{g1[i]}});
    end
  end
  wire signed [FB:0] dd1 = $signed({sf[FB-1], sf}) - $signed({st_[FB-1], st_});

  wire [H1-1:0] g2 = grant[H1-1:0] & {H1{run2}};
  wire [HB*H1-1:0] h1, h1o_w;
  reg  [HB-1:0] sh, sho;
  always @* begin
    sh = {HB{1'b0}}; sho = {HB{1'b0}};
    for (i = 0; i < H1; i = i + 1) begin
      sh  = sh  | (h1[HB*i +: HB]    & {HB{g2[i]}});
      sho = sho | (h1o_w[HB*i +: HB] & {HB{g2[i]}});
    end
  end
  wire signed [HB:0] dd2 = $signed({1'b0, sh}) - $signed({1'b0, sho});

  reg  [NA1-1:0] ra1; reg [15:0] rb1; reg ds1; reg [FB-1:0] dm1;
  reg  [NA2-1:0] ra2; reg [15:0] rb2; reg ds2; reg [FB-1:0] dm2;
  reg  [NA1-1:0] ra1_d; reg [15:0] rb1_d; reg [NA2-1:0] ra2_d; reg [15:0] rb2_d;
  always @* begin
    ra1_d = ZERO; rb1_d = ZERO; ra2_d = ZERO; rb2_d = ZERO;
    for (i = 0; i < F; i = i + 1)  if (g1[i]) begin ra1_d[i / 16] = 1'b1; rb1_d[i % 16] = 1'b1; end
    for (i = 0; i < H1; i = i + 1) if (g2[i]) begin ra2_d[i / 16] = 1'b1; rb2_d[i % 16] = 1'b1; end
  end
  wire r1_clk, r2_clk;
  `NEAT_FB_ICG(u_icg_r1, core_nn_clk, rst_q | (run1 & any), r1_clk)
  `NEAT_FB_ICG(u_icg_r2, core_nn_clk, rst_q | (run2 & any), r2_clk)
  always @(posedge r1_clk) begin
    ra1 <= rst_q ? ZERO : ra1_d; rb1 <= rst_q ? ZERO : rb1_d;
    ds1 <= rst_q ? 1'b0 : dd1[FB]; dm1 <= rst_q ? ZERO : (dd1[FB] ? -dd1[FB-1:0] : dd1[FB-1:0]);
  end
  always @(posedge r2_clk) begin
    ra2 <= rst_q ? ZERO : ra2_d; rb2 <= rst_q ? ZERO : rb2_d;
    ds2 <= rst_q ? 1'b0 : dd2[HB]; dm2 <= rst_q ? ZERO : {{(FB-HB){1'b0}}, (dd2[HB] ? -dd2[HB-1:0] : dd2[HB-1:0])};
  end
  wire [2*H1-1:0] code1;
  wire [2*H2-1:0] code2;
  generate if (BANK_B) begin : g_rom_b
    neat_fb2_rom_l1 u_r1 (.ra(ra1), .rb(rb1), .w(code1));
    neat_fb2_rom_l2 u_r2 (.ra(ra2), .rb(rb2), .w(code2));
  end else begin : g_rom_a
    neat_fb_rom_l1 u_r1 (.ra(ra1), .rb(rb1), .w(code1));
    neat_fb_rom_l2 u_r2 (.ra(ra2), .rb(rb2), .w(code2));
  end endgenerate

  wire [AW1*H1-1:0] acc1;
  neat_fb_accumulators #(.N(H1), .AW(AW1), .DB(FB), .GROUP(4), .LGROUP(16)) u_acc1 (
    .clk(core_nn_clk), .rq(rq1_dly), .reset(rst_q),
    .code(code1), .d_sign(ds1), .d_mag(dm1), .acc(acc1));
  wire [AW2*H2-1:0] acc2;
  neat_fb_accumulators #(.N(H2), .AW(AW2), .DB(FB), .GROUP(4), .LGROUP(16)) u_acc2 (
    .clk(core_nn_clk), .rq(rq2_dly), .reset(rst_q),
    .code(code2), .d_sign(ds2), .d_mag(dm2), .acc(acc2));

  // ReLU with operand isolation (HS = 2 for AW = 14 matches HS = 4 for AW = 16 with 0-LSB difference)
  wire iso1 = (st_dly == F_CM1) | run2 | (st_dly == F_CM2);
  wire iso2 = (st_dly == F_CM2) | run3 | f_out_dly;
  function automatic [HB-1:0] relu;
    input signed [AW1-1:0] a;
    reg [AW1-1:0] t;
    begin
      t = a + (1 << (HS - 1));
      if (a[AW1-1]) relu = ZERO;
      else if (|(t[AW1-1:0] >> (HS + HB))) relu = {HB{1'b1}};
      else relu = t[HS +: HB];
    end
  endfunction
  function automatic [HB-1:0] coarse_relu;
    input signed [AW1-1:0] a;
    reg [AW1-1:0] t;
    begin
      t = a + (1 << HS);
      if (a[AW1-1]) coarse_relu = ZERO;
      else if (|(t >> (HS + HB))) coarse_relu = {HB{1'b1}};
      else coarse_relu = {t[HS+1 +: HB-1], 1'b0};
    end
  endfunction
  neat_fb_snapshot #(.N(H1), .BITS(HB), .GROUP(4)) u_h1_snapshot (
    .clk(core_nn_clk), .reset(rst_q), .commit(st_dly == F_CM2), .changed(nz_h1), .value(h1), .snapshot(h1o_w));
  genvar gk;
  generate for (gk = 0; gk < H1; gk = gk + 1) begin : g_l1
    wire signed [AW1-1:0] a = acc1[AW1*gk +: AW1];
    assign h1[HB*gk +: HB] = coarse_relu(a & {AW1{iso1}});
    assign nz_h1[gk] = (h1[HB*gk +: HB] != h1o_w[HB*gk +: HB]);
  end endgenerate
  wire [HB*H2-1:0] h2, h2o_w;
  neat_fb_snapshot #(.N(H2), .BITS(HB), .GROUP(4)) u_h2_snapshot (
    .clk(core_nn_clk), .reset(rst_q), .commit(f_out_dly), .changed(nz_h2), .value(h2), .snapshot(h2o_w));
  generate for (gk = 0; gk < H2; gk = gk + 1) begin : g_l2
    wire signed [AW2-1:0] a = acc2[AW2*gk +: AW2];
    assign h2[HB*gk +: HB] = relu(a & {AW2{iso2}});
    assign nz_h2[gk] = (h2[HB*gk +: HB] != h2o_w[HB*gk +: HB]);
  end endgenerate

  // ------------------------------------------------ read-out: 3 taps x 2 axes (core_nn_clk)
  wire [H2-1:0] g3 = grant[H2-1:0] & {H2{run3}};
  reg  [HB-1:0] s3h, s3o;
  reg  [47:0]   s3w;
  localparam [7:0] LZM = 8'hFF << `NEAT_FB_LZ;       // Nahata: the read-out weights are multiples of 2^`NEAT_FB_LZ
  always @* begin
    s3h = ZERO; s3o = ZERO; s3w = ZERO;
    for (i = 0; i < H2; i = i + 1) begin
      s3h = s3h | (h2[HB*i +: HB]    & {HB{g3[i]}});
      s3o = s3o | (h2o_w[HB*i +: HB] & {HB{g3[i]}});
      s3w = s3w | (ro_w[48*i +: 48]  & {6{LZM}} & {48{g3[i]}});
    end
  end
  wire [47:0] s3w_dly;
  generate
    for (ga = 0; ga < 48; ga = ga + 1) begin : g_s3w_hold
      neat_hold #(.N(NH4)) u_h_s3w (.a(s3w[ga]), .y(s3w_dly[ga]));
    end
  endgenerate
  wire p_clk3;
  `NEAT_FB_ICG(u_icg_p3, core_nn_clk, rst_q | (run3 & any), p_clk3)
  reg signed [HB:0] pd;
  reg [47:0] pw;
  always @(posedge p_clk3) begin
    pd <= rst_q ? ZERO : $signed({1'b0, s3h}) - $signed({1'b0, s3o});
    pw <= rst_q ? ZERO : s3w_dly;
  end
  wire u_en = rst_q | rq3_dly;
  genvar gt_g, gt;
  generate for (gt_g = 0; gt_g < 3; gt_g = gt_g + 1) begin : g_u_grp
    wire u_clk;
    `NEAT_FB_ICG(u_icg_u, core_nn_clk, u_en, u_clk)
    for (gt = 2 * gt_g; gt < 2 * gt_g + 2; gt = gt + 1) begin : g_u
      wire signed [HB+8:0] pr = pd * $signed(pw[8*gt +: 8]);
      reg  signed [UB-1:0] ur;
      always @(posedge u_clk) ur <= rst_q ? {UB{1'b0}} : ur + {{(UB-HB-9){pr[HB+8]}}, pr};
      assign dots[UB*gt +: UB] = ur;
    end
  end endgenerate

  // ------------------------------------------------ control (uniform depth-2 fsm_clk behind core_ing_clk)
  wire any_dly;
  neat_hold #(.N(NH6)) u_h_any (.a(any), .y(any_dly));
  wire idle_dly = (st_dly == F_IDLE) & ~f_out_dly & ~f_tick_dly;
  wire fsm_en   = rst_q | ev_take_q | start_dly | (~idle_dly) | rq_in_dly;
  wire fsm_clk;
  `NEAT_FB_ICG(u_icg_fsm, core_ing_clk, fsm_en, fsm_clk)
  always @(posedge fsm_clk) begin
    if (rst_q) begin
      st <= F_IDLE; f_out <= B0; f_tick <= B0; turn <= ZERO;
      rq_in <= B0; rq1 <= B0; rq2 <= B0; rq3 <= B0;
    end else begin
      rq_in <= ev_take_q | start_dly;
      rq1 <= run1_c & any_dly; rq2 <= run2_c & any_dly; rq3 <= run3_c & any_dly;
      f_out <= B0; f_tick <= start_dly;
      if (f_out) turn <= turn + B1;
      case (st)
        F_IDLE: if (f_tick & step_now) st <= F_FILT;
        F_FILT: if (last_slot_c_dly) st <= F_LD1;
        F_LD1:  st <= F_RUN1;
        F_RUN1: if (!any_dly) st <= F_CM1;
        F_CM1:  st <= F_RUN2;
        F_RUN2: if (!any_dly) st <= F_CM2;
        F_CM2:  st <= F_RUN3;
        F_RUN3: if (!any_dly) begin st <= F_IDLE; f_out <= B1; end
        default: st <= F_IDLE;
      endcase
    end
  end
  assign out_valid = f_out | (f_tick & ~step_now);
endmodule

module neat_fb_readout #(
  parameter integer UB = 24, RK3 = 3, RK5 = 5,
  parameter integer S0 = `NEAT_FB_S0, S3 = `NEAT_FB_S3, S5 = `NEAT_FB_S5,
  parameter integer HP = `NEAT_FB_KHP
)(
  input  wire            clk,
  input  wire            reset,
  input  wire            commit,
  input  wire [6*UB-1:0] dots_a,
  input  wire [6*UB-1:0] dots_b,
  output wire            out_valid,
  output wire [31:0]     out_x,
  output wire [31:0]     out_y,
  output wire            clk_req
);
  localparam integer YB = UB + 5;
  localparam signed [YB-1:0] YZERO = {YB{1'b0}};
  wire signed [UB:0] u [0:5];
  genvar gt;
  generate for (gt = 0; gt < 6; gt = gt + 1) begin : g_sum
    wire signed [UB-1:0] a = dots_a[UB*gt +: UB];
    wire signed [UB-1:0] b = dots_b[UB*gt +: UB];
    assign u[gt] = $signed({a[UB-1], a}) + $signed({b[UB-1], b});
  end endgenerate

  reg hp_pending, valid_q;
  always @(posedge clk) begin
    if (reset) begin hp_pending <= 1'b0; valid_q <= 1'b0; end
    else begin hp_pending <= commit; valid_q <= hp_pending; end
  end
  assign out_valid = valid_q;
  assign clk_req = commit | hp_pending | valid_q;

  wire commit_q, hp_pending_q, rst_ro_q;
  neat_hold u_h_commit (.a(commit),     .y(commit_q));
  neat_hold u_h_hp     (.a(hp_pending), .y(hp_pending_q));
  neat_hold u_h_rst_ro (.a(reset),      .y(rst_ro_q));

  wire o_clk;
  `NEAT_FB_ICG(u_icg_o, clk, reset | commit_q, o_clk)
  reg signed [YB-1:0] z3x, z3y, z5x, z5y;
  always @(posedge o_clk) begin
    if (rst_ro_q) begin z3x <= YZERO; z3y <= YZERO; z5x <= YZERO; z5y <= YZERO; end
    else begin
      z3x <= z3x - (z3x >>> RK3) + u[2]; z3y <= z3y - (z3y >>> RK3) + u[3];
      z5x <= z5x - (z5x >>> RK5) + u[4]; z5y <= z5y - (z5y >>> RK5) + u[5];
    end
  end
  wire signed [YB-1:0] yx = (u[0] >>> S0) + (z3x >>> S3) + (z5x >>> S5);
  wire signed [YB-1:0] yy = (u[1] >>> S0) + (z3y >>> S3) + (z5y >>> S5);

  wire o2_clk;
  `NEAT_FB_ICG(u_icg_o2, clk, reset | hp_pending_q, o2_clk)
  reg  signed [YB:0] ox, oy;
  generate if (HP > 0) begin : g_hp
    reg  signed [YB+HP-1:0] lpx, lpy;
    wire signed [YB+HP-1:0] mx = lpx >>> HP;
    wire signed [YB+HP-1:0] my = lpy >>> HP;
    wire signed [YB:0] hx = {yx[YB-1], yx} - mx[YB:0];
    wire signed [YB:0] hy = {yy[YB-1], yy} - my[YB:0];
    always @(posedge o2_clk) begin
      if (rst_ro_q) begin lpx <= {(YB+HP){1'b0}}; lpy <= {(YB+HP){1'b0}}; ox <= {(YB+1){1'b0}}; oy <= {(YB+1){1'b0}}; end
      else begin
        lpx <= lpx + {{(HP-1){hx[YB]}}, hx};
        lpy <= lpy + {{(HP-1){hy[YB]}}, hy};
        ox <= hx; oy <= hy;
      end
    end
  end else begin : g_nohp
    always @(posedge o2_clk) begin
      if (rst_ro_q) begin ox <= {(YB+1){1'b0}}; oy <= {(YB+1){1'b0}}; end
      else begin ox <= {yx[YB-1], yx}; oy <= {yy[YB-1], yy}; end
    end
  end endgenerate
  assign out_x = {{(31-YB){ox[YB]}}, ox};
  assign out_y = {{(31-YB){oy[YB]}}, oy};
endmodule

module neat_fb_snapshot #(parameter integer N = 4, parameter integer BITS = 8, parameter integer GROUP = 4) (
  input  wire              clk,
  input  wire              reset,
  input  wire              commit,
  input  wire [N-1:0]      changed,
  input  wire [N*BITS-1:0] value,
  output reg  [N*BITS-1:0] snapshot
);
  genvar group_id;
  generate for (group_id = 0; GROUP * group_id < N; group_id = group_id + 1) begin : g_snapshot
    localparam integer FIRST = GROUP * group_id;
    localparam integer WIDTH = (N - FIRST < GROUP) ? N - FIRST : GROUP;
    wire group_clk;
    `NEAT_FB_ICG(u_icg_snapshot, clk, reset | (commit & (|changed[FIRST +: WIDTH])), group_clk)
    always @(posedge group_clk)
      snapshot[BITS*FIRST +: BITS*WIDTH] <= reset ? {(BITS*WIDTH){1'b0}} : value[BITS*FIRST +: BITS*WIDTH];
  end endgenerate
endmodule
