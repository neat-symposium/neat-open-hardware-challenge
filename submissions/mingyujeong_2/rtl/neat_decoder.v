// Modified for Spec 011 Track 11A (sub_11a): 15-root-ICG phase-split uniform-depth-2 clock hierarchy, 14-bit ternary FB
// accumulators with 2-bit {sign, nz} ROMs, and optional SHARED_IN_DEC 7->97 input-channel decoder sharing (Apache-2.0).
// Built on doublemlabs's activity-paced hybrid release (Apache-2.0), KS^2, Hyper Grey, MASIHA, smallwave, and J.d'Arc.
`timescale 1ns/1ps
`include "neat_config.vh"       // generated: the constants of both parts (NEAT_... spiking, NEAT_FB_... filter bank)
`include "neat_weights.vh"      // generated: the spiking ROM and both filter banks' 2-bit ternary hidden-layer ROMs
`ifndef NEAT_ICG
`ifdef NEAT_SYNTH
  `define NEAT_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif
`endif
`ifndef NEAT_SHARED_IN_DEC
  `define NEAT_SHARED_IN_DEC 1
`endif
module neat_decoder #(
  parameter integer SHARED_IN_DEC = `NEAT_SHARED_IN_DEC
)(
  input  wire        clk,
  input  wire        reset,       // synchronous, active high
  input  wire        cfg_valid,
  output wire        cfg_ready,
  input  wire [15:0] cfg_addr,
  input  wire [31:0] cfg_data,
  input  wire        ev_valid,
  output wire        ev_ready,
  input  wire [6:0]  ev_ch,       // 0..95
  input  wire        tick,        // one-cycle pulse after the last event of the bin
  output wire        out_valid,   // one cycle per bin
  output wire [31:0] out_x,
  output wire [31:0] out_y,
  output wire        clk_req      // 0: the clock may be stopped
);
  localparam integer SB = `NEAT_WB + 17;
  localparam integer UB = 24;
  localparam integer NR = 97;

  // ------------------------------------------------------------------ configuration
  wire sel_a  = (cfg_addr[15:10] == 6'd0);
  wire sel_sn = (cfg_addr[15:10] == 6'd1);
  wire sel_q  = (cfg_addr == 16'h0800);
  wire sel_b  = (cfg_addr[15:10] == 6'd3);
  wire a_cfg_ready, b_cfg_ready, sn_cfg_ready;
  wire [15:0] local_cfg_addr = {6'd0, cfg_addr[9:0]};
  assign cfg_ready = sel_a ? a_cfg_ready : sel_b ? b_cfg_ready : sel_sn ? sn_cfg_ready : 1'b1;
  wire q_clk;
  `NEAT_ICG(u_icg_q, clk, cfg_valid & sel_q, q_clk)
  wire [3:0] qx_dly, qy_dly;
  genvar gq;
  generate
    for (gq = 0; gq < 4; gq = gq + 1) begin : g_q_hold
      neat_hold #(.N(6)) u_h_qx (.a(cfg_data[gq]),     .y(qx_dly[gq]));
      neat_hold #(.N(6)) u_h_qy (.a(cfg_data[gq + 8]), .y(qy_dly[gq]));
    end
  endgenerate
  reg [3:0] qx, qy;
  always @(posedge q_clk) begin qx <= qx_dly; qy <= qy_dly; end

  // ------------------------------------------------------------------ the three branches
  wire a_ev_ready, b_ev_ready, sn_ev_ready, a_ov, b_ov, sn_ov, a_req, b_req, sn_req;
  wire a_fb_idle, b_fb_idle;
  wire [NR-1:0] fb_shared_row_oh, b_unused_row_oh;
  wire [6*UB-1:0] a_dots, b_dots;
  wire [31:0] sn_x, sn_y;
  neat_fb #(
    .BANK_B(0), .UB(UB), .USE_EXT_ROW_OH(0)
  ) u_fb_a (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_a), .cfg_ready(a_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(b_ev_ready & sn_ev_ready), .ev_ready(a_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .peer_fb_idle(SHARED_IN_DEC ? b_fb_idle : 1'b1), .idle_out(a_fb_idle),
    .ext_row_oh({NR{1'b0}}), .row_oh_out(fb_shared_row_oh),
    .out_valid(a_ov), .dots(a_dots), .clk_req(a_req));
  neat_fb #(
    .BANK_B(1), .UB(UB), .USE_EXT_ROW_OH(SHARED_IN_DEC ? 1 : 0)
  ) u_fb_b (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_b), .cfg_ready(b_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & sn_ev_ready), .ev_ready(b_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .peer_fb_idle(SHARED_IN_DEC ? a_fb_idle : 1'b1), .idle_out(b_fb_idle),
    .ext_row_oh(fb_shared_row_oh), .row_oh_out(b_unused_row_oh),
    .out_valid(b_ov), .dots(b_dots), .clk_req(b_req));
  neat_snn #(.UNIQUE_BIN_EVENTS(1)) u_snn (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_sn), .cfg_ready(sn_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & b_ev_ready), .ev_ready(sn_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .out_valid(sn_ov), .out_x(sn_x), .out_y(sn_y), .clk_req(sn_req));
  assign ev_ready = a_ev_ready & b_ev_ready & sn_ev_ready;

  // ------------------------------------------------------------------ the output of a bin
  reg a_done, b_done, sn_done;
  wire complete = (a_done | a_ov) & (b_done | b_ov) & (sn_done | sn_ov);
  always @(posedge clk) begin
    if (reset | complete) begin a_done <= 1'b0; b_done <= 1'b0; sn_done <= 1'b0; end
    else begin
      a_done <= a_done | a_ov;
      b_done <= b_done | b_ov;
      sn_done <= sn_done | sn_ov;
    end
  end
  wire [31:0] fb_x, fb_y;
  wire readout_req;
  neat_fb_readout #(.UB(UB), .RK3(4), .RK5(7)) u_filter_readout (
    .clk(clk), .reset(reset), .commit(complete), .dots_a(a_dots), .dots_b(b_dots),
    .out_valid(out_valid), .out_x(fb_x), .out_y(fb_y), .clk_req(readout_req));

  wire cap_clk, rst_cap_q;
  neat_hold #(.N(6)) u_h_rst_cap (.a(reset), .y(rst_cap_q));
  `NEAT_ICG(u_icg_cap, clk, reset | sn_ov, cap_clk)
  reg signed [SB-1:0] sx_q, sy_q;
  always @(posedge cap_clk) begin
    if (rst_cap_q) begin sx_q <= {SB{1'b0}}; sy_q <= {SB{1'b0}}; end
    else begin sx_q <= sn_x[SB-1:0]; sy_q <= sn_y[SB-1:0]; end
  end
  wire signed [SB+1:0] sx_w = {sx_q, 2'b00};
  wire signed [SB+1:0] sy_w = {sy_q, 2'b00};
  wire signed [SB+1:0] sx_s = sx_w >>> qx;
  wire signed [SB+1:0] sy_s = sy_w >>> qy;
  assign out_x = fb_x + {{(30-SB){sx_s[SB+1]}}, sx_s};
  assign out_y = fb_y + {{(30-SB){sy_s[SB+1]}}, sy_s};
  assign clk_req = a_req | b_req | sn_req | a_done | b_done | sn_done | readout_req;
endmodule
