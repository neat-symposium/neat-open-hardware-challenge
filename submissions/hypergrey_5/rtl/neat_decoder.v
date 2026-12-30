`include "neat_read_masks.vh"
// Modified from doublemlabs' release (Apache-2.0): two memory networks (rtl/neat_mem.v) take the place of the second filter bank.
// Modified from KS^2's release (Apache-2.0): two spiking groups, and the filter banks step at the pace of the input.
// Modified by Hyper Grey from MASIHA's Apache-2.0 release for two filter paths with shared temporal readout and one spiking path.
// The filter network builds on J.d'Arc's GamAM-MLP (Apache-2.0).
`timescale 1ns/1ps
`include "neat_config.vh"       // generated: the constants of both parts (NEAT_... spiking, NEAT_FB_... filter bank)
`include "neat_mem_config.vh"    // generated: the first memory network
`include "neat_mem2_config.vh"   // generated: the second one
`include "neat_weights.vh"      // generated: the spiking ROM and the hidden-layer ROMs of the filter bank and the memory networks
// NEAT Open Hardware Challenge: a decoder of four parts that see the same events.
//
//   u_snn           rtl/neat_snn.v    two sparse recurrent spiking groups
//   u_fb_a          rtl/neat_fb.v     a filter bank and its power-of-two hidden layers
//   u_mem_a, u_mem_b rtl/neat_mem.v    two small networks with memory
//
// The six dot products of the last three join before the shared integrators, shifts and high-pass. Their output is
// added to the spiking output, whose two session-specific shifts QX and QY align the output scales.
//
// Configuration words (32 bits, each in its own range of addresses):
//   0x0000 .. 0x03ff   the filter bank, at its own addresses (input projection, read-out)
//   0x0400 .. 0x07ff   the spiking part, its word a at 0x0400 + a (bias row, read-out)
//   0x0800             QX in bits 3..0, QY in bits 11..8
//   0x0c00 .. 0x0fff   the first memory network, its word a at 0x0c00 + a (threshold, read-out)
//   0x1000 .. 0x13ff   the second memory network, its word a at 0x1000 + a
`ifndef NEAT_ICG
`ifdef NEAT_SYNTH
  `define NEAT_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif
`endif
module neat_e5_core (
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
  output wire        clk_req,
  output wire [335:0] forest_a,
  output wire [559:0] forest_b, forest_e5,
  output wire [479:0] forest_c,
  output wire [99:0] observer_dots
);
  localparam integer SB = `NEAT_WB + 17;
  localparam integer UB = 24;

  // ------------------------------------------------------------------ configuration
  wire sel_a  = (cfg_addr[15:10] == 6'd0);
  wire sel_sn = (cfg_addr[15:10] == 6'd1);
  wire sel_q  = (cfg_addr == 16'h0800);
  wire sel_b  = (cfg_addr[15:10] == 6'd3);
  wire sel_c  = (cfg_addr[15:10] == 6'd4);                // the second memory network
  wire a_cfg_ready, b_cfg_ready, c_cfg_ready, sn_cfg_ready;
  wire [15:0] local_cfg_addr = {6'd0, cfg_addr[9:0]};
  wire sel_e5 = (cfg_addr[15:10] == 6'd5);
  wire e5_cfg_ready, e5_ev_ready;
  wire e5_ov, e5_req;
  wire [6*UB-1:0] e5_dots;
  reg e5_done;
  assign cfg_ready = sel_a ? a_cfg_ready : sel_b ? b_cfg_ready : sel_c ? c_cfg_ready : sel_sn ? sn_cfg_ready : sel_e5 ? e5_cfg_ready : 1'b1;
  wire q_clk;
  `NEAT_ICG(u_icg_q, clk, cfg_valid & sel_q, q_clk)
  reg [3:0] qx, qy;
  always @(posedge q_clk) begin qx <= cfg_data[3:0]; qy <= cfg_data[11:8]; end

  // ------------------------------------------------------------------ the three branches
  // Each branch takes the event only when both of its peers are ready at the same edge.
  wire a_ev_ready, b_ev_ready, c_ev_ready, sn_ev_ready, a_ov, b_ov, c_ov, sn_ov, a_req, b_req, c_req, sn_req;
  wire [6*UB-1:0] a_dots, b_dots, c_dots;
  wire [31:0] sn_x, sn_y;
  neat_fb #(.UB(UB)) u_fb_a (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_a), .cfg_ready(a_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(b_ev_ready & c_ev_ready & sn_ev_ready & e5_ev_ready), .ev_ready(a_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .out_valid(a_ov), .dots(a_dots), .clk_req(a_req), .forest_state(forest_a));
  // two memory networks
  neat_mem #(.READ_WRITABLE(`HG_MEM_A_WRITABLE), .READ_FIXED(`HG_MEM_A_FIXED), .UB(UB)) u_mem_a (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_b), .cfg_ready(b_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & c_ev_ready & sn_ev_ready & e5_ev_ready), .ev_ready(b_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .out_valid(b_ov), .dots(b_dots), .clk_req(b_req), .forest_state(forest_b));
  neat_mem #(.READ_WRITABLE(`HG_MEM_B_WRITABLE), .READ_FIXED(`HG_MEM_B_FIXED), .NET(1), .UB(UB), .H(`NEAT_MEM2_H), .DB1(`NEAT_MEM2_DB1), .DB2(`NEAT_MEM2_DB2), .DB3(`NEAT_MEM2_DB3), .AIB(`NEAT_MEM2_AIB), .ZB(`NEAT_MEM2_ZB), .AW1(`NEAT_MEM2_AW1), .AW2(`NEAT_MEM2_AW2), .UW(`NEAT_MEM2_UW),
    .M1(`NEAT_MEM2_M1), .M2(`NEAT_MEM2_M2), .SI(`NEAT_MEM2_SI), .SR(`NEAT_MEM2_SR),
    .K0(`NEAT_MEM2_K0), .K1(`NEAT_MEM2_K1), .K2(`NEAT_MEM2_K2), .K3(`NEAT_MEM2_K3)) u_mem_b (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_c), .cfg_ready(c_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & b_ev_ready & sn_ev_ready & e5_ev_ready), .ev_ready(c_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .out_valid(c_ov), .dots(c_dots), .clk_req(c_req), .forest_state(forest_c));
  neat_snn #(.UNIQUE_BIN_EVENTS(1)) u_snn (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_sn), .cfg_ready(sn_cfg_ready), .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & b_ev_ready & c_ev_ready & e5_ev_ready), .ev_ready(sn_ev_ready), .ev_ch(ev_ch), .tick(tick),
    .out_valid(sn_ov), .out_x(sn_x), .out_y(sn_y), .clk_req(sn_req));
  neat_e5 u_e5 (
    .clk(clk), .reset(reset),
    .cfg_valid(cfg_valid & sel_e5), .cfg_ready(e5_cfg_ready),
    .cfg_addr(local_cfg_addr), .cfg_data(cfg_data),
    .ev_valid(ev_valid), .ev_ok(a_ev_ready & b_ev_ready & c_ev_ready & sn_ev_ready), .ev_ready(e5_ev_ready),
    .ev_ch(ev_ch), .tick(tick), .out_valid(e5_ov),
    .dots(e5_dots), .clk_req(e5_req), .forest_state(forest_e5));
  assign ev_ready = a_ev_ready & b_ev_ready & c_ev_ready & sn_ev_ready & e5_ev_ready;

  // ------------------------------------------------------------------ the output of a bin
  // The filter dot products remain stable. The spiking output only lasts one cycle and is captured below.
  reg a_done, b_done, c_done, sn_done;
  wire complete = (a_done | a_ov) & (b_done | b_ov) & (c_done | c_ov) & (sn_done | sn_ov) & (e5_done | e5_ov);
  always @(posedge clk) begin
    if (reset | complete) begin a_done <= 1'b0; b_done <= 1'b0; c_done <= 1'b0; sn_done <= 1'b0; end
    else begin
      a_done <= a_done | a_ov;
      b_done <= b_done | b_ov;
      c_done <= c_done | c_ov;
      sn_done <= sn_done | sn_ov;
    end
  end
  always @(posedge clk) begin
    if (reset | complete) begin
      e5_done <= 1'b0;
    end else begin
      e5_done <= e5_done | e5_ov;
    end
  end
  // the units of the memory network have fewer bits than the filter bank's: the same read-out codes after a fixed shift
  wire [6*UB-1:0] b_scaled;
  genvar gs;
  generate for (gs = 0; gs < 6; gs = gs + 1) begin : g_bs
    wire [UB-1:0] bc = b_dots[UB*gs +: UB] + c_dots[UB*gs +: UB]
        + e5_dots[UB*gs +: UB];
    assign b_scaled[UB*gs +: UB] = bc << `NEAT_MEM_OUT_SHIFT;
  end endgenerate
  assign observer_dots = {
    c_dots[47:24], 1'b0, c_dots[23:0], 1'b0,
    a_dots[47], a_dots[47:24], a_dots[23], a_dots[23:0]
  };
  wire [31:0] fb_x, fb_y;
  wire readout_req;
  neat_fb_readout #(.UB(UB), .RK3(4), .RK5(7)) u_filter_readout (
    .clk(clk), .reset(reset), .commit(complete), .dots_a(a_dots), .dots_b(b_scaled),
    .out_valid(out_valid), .out_x(fb_x), .out_y(fb_y), .clk_req(readout_req));

  wire cap_clk;
  `NEAT_ICG(u_icg_cap, clk, reset | sn_ov, cap_clk)
  reg signed [SB-1:0] sx_q, sy_q;
  always @(posedge cap_clk) begin
    if (reset) begin sx_q <= {SB{1'b0}}; sy_q <= {SB{1'b0}}; end
    else begin sx_q <= sn_x[SB-1:0]; sy_q <= sn_y[SB-1:0]; end
  end
  wire signed [SB+1:0] sx_w = {sx_q, 2'b00};
  wire signed [SB+1:0] sy_w = {sy_q, 2'b00};
  wire signed [SB+1:0] sx_s = sx_w >>> qx;
  wire signed [SB+1:0] sy_s = sy_w >>> qy;
  assign out_x = fb_x + {{(30-SB){sx_s[SB+1]}}, sx_s};
  assign out_y = fb_y + {{(30-SB){sy_s[SB+1]}}, sy_s};
  assign clk_req = a_req | b_req | c_req | sn_req | a_done | b_done | c_done | sn_done | e5_req | e5_done | readout_req;
endmodule
