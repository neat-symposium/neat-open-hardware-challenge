// The decoder: a filter bank on the input spikes (fbf) and one engine (fb_eng) that computes the main part and the recurrent part behind it, both in fbn.v.
// The filters step in every bin. The main part runs when S input spikes have come in since its last run, the recurrent part steps with the first
// run that finds RS spikes since its last step. The output is the sum of both, smoothed once per bin: z = z - (z >> k) + sum, a leak of 2^-k and a gain of 2^k.
// Configuration: 0 + 3 b + i = word i (32 electrodes) of bit b of the read-in weights, the lowest bit of the first column first; 2048 + h = read-out weights {y, x} of unit h, first the units of the
// main part's second layer, then the units of the recurrent part or parts; 4096: {RS, k, S}, 5, 2 and 5 bits;
// 6144 + i: the bits of the filters' means that differ between sessions, 32 per word.
`default_nettype none
module neat_decoder (
  input wire clk, input wire reset, input wire cfg_valid, output wire cfg_ready, input wire [15:0] cfg_addr,
  input wire [31:0] cfg_data, input wire ev_valid, output wire ev_ready, input wire [6:0] ev_ch, input wire tick,
  output wire out_valid, output wire [31:0] out_x, output wire [31:0] out_y, output wire clk_req);
`include "neat_config.vh"
  assign cfg_ready = 1'b1;
  assign ev_ready = 1'b1;
  // reset from a flip-flop: one clean edge for the asynchronous resets inside. Low active like the library's flip-flops: with a high
  // active one synthesis puts an inverter in front of every flip-flop
  reg rst_c, rstn;
  // Every register is about equally many clock gates away from clk: the flow fills up shorter paths with delay cells that switch in every cycle. F_ck: input, filters and
  // output; E_ck: the engine without its banks; C_ck: what is loaded, one gate for a quarter of the addresses and one for all
  // G_ck: what only a step of the recurrent part needs
  wire F_ck, E_ck, G_ck;
  wire [4:0] C_ck;
  genvar i;
  generate for (i = 0; i < 4; i = i + 1) begin : g_cc esd_cg c_c (.clk(clk), .en(cfg_valid & (cfg_addr[1:0] == i)), .gclk(C_ck[i])); end endgenerate
  wire F_vs;
  esd_cg c_c (.clk(clk), .en(cfg_valid | F_vs), .gclk(C_ck[4]));      // also for the registers of the filter outputs
  always @(posedge F_ck) rst_c <= reset;
  always @(negedge F_ck) rstn <= ~rst_c;           // like the control in fbn.v: from the falling edge, for hold
  reg [6:0] a;                                      // input spikes since the last run
  reg ev1;
  reg [11:0] sk;                                    // {RS, k, S}
  wire run = (a >= {2'b0, sk[4:0]});
  reg [7:0] b;                                      // input spikes since the last step of the recurrent part
  wire step = (b >= {3'b0, sk[11:7]});
  reg st;                                           // the run in progress is a step
  wire ck_a;
  esd_cg c_a (.clk(F_ck), .en(ev_valid | (tick & run)), .gclk(ck_a));
  always @(posedge ck_a or negedge rstn) if (!rstn) a <= 7'd31; else a <= tick ? 7'd0 : a + 7'd1;       // at most 30 + 96 spikes
  always @(posedge ck_a or negedge rstn)            // at most 30 + 126 spikes
    if (!rstn) begin b <= 8'd31; st <= 0; end
    else begin
      if (~tick) b <= b + 8'd1; else if (step) b <= 8'd0;
      if (tick) st <= step;
    end
  wire busy_f, busy_e, done, go, skip;
  always @(posedge F_ck or negedge rstn) if (!rstn) ev1 <= 0; else ev1 <= ev_valid;
  wire signed [FB_YB-1:0] yx, yy;
`include "neat_weights.vh"
  assign out_valid = done;
  wire ck_sk, ck_z;
  esd_cg c_sk (.clk(C_ck[4]), .en(cfg_valid & (cfg_addr[12:11] == 2)), .gclk(ck_sk));
  always @(posedge ck_sk) sk <= cfg_data[11:0];
  esd_cg c_z (.clk(F_ck), .en(done), .gclk(ck_z));
  localparam integer ZB = FB_YB + 3;                // two bits more for the gain
  reg signed [ZB-1:0] zx, zy;
  wire signed [ZB-1:0] nx, ny;
  leak #(.W(ZB)) l_x (.z(zx), .y({{3{yx[FB_YB-1]}}, yx}), .k(sk[6:5]), .n(nx));
  leak #(.W(ZB)) l_y (.z(zy), .y({{3{yy[FB_YB-1]}}, yy}), .k(sk[6:5]), .n(ny));
  always @(posedge ck_z or negedge rstn) if (!rstn) begin zx <= 0; zy <= 0; end else begin zx <= nx; zy <= ny; end
  assign out_x = {{(32-ZB){nx[ZB-1]}}, nx};
  assign out_y = {{(32-ZB){ny[ZB-1]}}, ny};
  assign clk_req = reset | rst_c | ~rstn | cfg_valid | ev_valid | tick | ev1 | busy_f | busy_e;
endmodule

// n = z - (z >> k) + y; for k = 0 the first part is zero
module leak #(parameter integer W = 8) (input wire signed [W-1:0] z, input wire signed [W-1:0] y, input wire [1:0] k, output wire signed [W-1:0] n);
  wire signed [W-1:0] h = k[1] ? (k[0] ? z >>> 3 : z >>> 2) : z >>> 1;
  wire signed [W-1:0] r = (|k) ? z - h : {W{1'b0}};
  assign n = r + y;
endmodule

// a line of the tables, kept as one cell so that a change switches few long wires
module esd_and (input wire a, input wire b, output wire x);
`ifdef NEAT_SYNTH
  sky130_fd_sc_hd__and2_1 g (.A(a), .B(b), .X(x));
`else
  assign x = a & b;
`endif
endmodule
// the fixed weights: or gates in small groups, one module each
`include "neat_rows.vh"
`default_nettype wire
