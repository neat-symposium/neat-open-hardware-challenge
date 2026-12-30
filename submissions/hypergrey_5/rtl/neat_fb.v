// Modified from doublemlabs' release (Apache-2.0): the read-out weights are multiples of a power of two, and their low bits have no flip-flops.
// Modified from KS^2's release (Apache-2.0): activity-paced steps, a tick row, separate slow stages, narrower filter sums.
// Modified by Hyper Grey to share filter arithmetic and gate upper accumulator bits.
// Adapted from MASIHA's Apache-2.0 release for two filter instances that expose their dot products to the shared readout.
`timescale 1ns/1ps
`include "neat_config.vh"       // generated: geometry, output shifts and feature dead-bands of both filter banks
// neat_fb: the filter-bank part of the hybrid decoder. A filter bank before a small network with power-of-two
// weights (96 -> 20 sums -> 80 filter features -> 96 -> 48, ReLU), ending in six read-out dot products.
//
// Where it comes from. The circuit is rtl/hyb_fb.v of smallwave's entry SNN-FB (Apache-2.0): the filter channel
// (neat_fb_ch), the neuron (neat_fb_nrn), the change-only updates of the two layers through one pending mask, the
// registered one-hot row codes, the sign-magnitude broadcast and the read-out products are theirs, unchanged but for
// the names. smallwave credit J.d'Arc's GamAM-MLP (Apache-2.0) for the filter bank before a power-of-two network and
// for the change-only updates. The original neuron adder derives from Akshobhya's
// SNN-FB, lower power (Apache-2.0). Hyper Grey uses full adders on bits 1 through 15,
// gated accumulator slices and five lanes per bank for the signed filter recurrences.
// MASIHA introduced the following changes.
//   * the input matrix is loaded per session (4 bits per weight, 80 bits per input channel, in flip-flops with an
//     enable on one configuration clock) and read through a multiplexer by the event's channel; theirs is fixed
//     logic, the same for the three sessions. The network that runs here is the one of pipeline/fb_train.py, which has one input
//     matrix per session;
//   * the module is a decoder part of its own, with the interface of rtl/neat_snn.v: it takes the configuration
//     words of its address range, accepts an event only when the other part accepts it too (ev_ok), keeps its own
//     core clock gate and clock request, and ends a bin with one out_valid cycle;
//   * a dead-band on the features of the two fast filter stages: a change of one step is not sent to layer 1, it
//     waits until the feature has moved two steps from the value layer 1 holds (DB0..DB3 below). Theirs sends
//     every change.
// The integer model is pipeline/fbs_int.py.
//
// Activity-paced steps (new here). In the circuits above a bank updates its filters and layers in every bin. Here it
// counts the accepted events and works only in the bins in which the count has reached a threshold loaded for the session,
// about once in four bins and more often when the electrodes are busy. In all other bins the bank only adds the rows of
// the events and of the tick to its input sums. The pace depends on the input alone, never on the number of bins.
//
// Per bin (all integer):
//   events:  acc[c] += Win[ch][c]; act += 1           (acc in the cycle after the event is taken)
//   tick:    acc[c] += Win[96][c], one cycle. If act < th: the bin ends here with the held output. Else act -= th and a step:
//            six cycles, five projections per cycle, a stage computes z += in - (z >>> K); S = z >>> K
//            four cycles: stage 0 takes x = acc << XS, stage 1 the new S of stage 0; then acc = 0
//            two cycles: the slow stages 2, 3 and 4 of half of the projections, the other half in the next step;
//            stages 2 and 4 take the S of stage 1, stage 3 the new S of stage 2
//            features f = sat8(round(S >> m)) of stages 0, 1, 3 and 4  -> 4 P features, index q * P + c
//   L1:      for every feature that is sent (|f - ft| >= its block's dead-band; ft: the value last sent):
//            a1[k] += W1[j][k] * (f[j] - ft[j]); then ft[j] = f[j]
//   L2:      h1 = clamp(2 * ((a1 + 16) >> 5), 0, 127); for every h1 that changed: a2 += W2 * dh1; then h1o = h1
//   out:     h2 = clamp((a2 + 8) >> 4, 0, 127); for every changed h2: u[t][axis] += w_ro[t][k][axis] * dh2  (t = taps with shifts 0, 4, 7)
//   joint read-out: add the dot products of the two banks before applying the shared temporal read-out.
// Cycles after the tick: 1 without a step; with one, 12 and one for every sent feature, changed h1 and changed h2.
//
// Configuration (cfg_ready is always 1): word 3 r + w (r = 0..96, w = 0..2) holds the weights 8 w .. 8 w + 7 of
// input channel r (96: the tick), 4 bits each, the first in the lowest bits (word 2 holds four weights; that of row
// 96 also the threshold th in bits 16..23); then 72 words with the
// read-out bytes: byte 6 k + t of neuron k, t = w0x, w0y, w3x, w3y, w5x, w5y, the first byte in the lowest bits.
`ifdef NEAT_SYNTH
  `define NEAT_FB_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define NEAT_FB_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif
// The adder cone of a persistent PoT neuron as one combinational module: the next accumulator value, d = acc + (+-)(mag << {0,1,2})
// (two's complement: the term xor'ed with neg, plus neg), zero in reset.
// Hyper Grey uses a chain of full adders for the 16-bit synthesis view.
// The behavioral expression below is the reference for all input combinations.
`ifndef NEAT_FB_LZ
`define NEAT_FB_LZ 0
`endif
module neat_fb_nrn_cone #(parameter integer AW = 16, parameter integer DB = 8) (
  input  wire [AW-1:0] acc,
  input  wire [2:0]    code,     // {sign, mag}: mag 0 -> 0, 1 -> x1, 2 -> x2, 3 -> x4
  input  wire          d_sign,
  input  wire [DB-1:0] d_mag,
  input  wire          reset,
  output wire [AW-1:0] d
);
  generate
`ifdef NEAT_SYNTH
    if (AW == 16 && DB == 8) begin : g_net   // 62 cells
      wire carry10, carry11, carry12, carry13, carry14, carry15, carry16, carry2, carry3, carry4;
      wire carry5, carry6, carry7, carry8, carry9, n0, n1, n10, n11, n12;
      wire n13, n16, n17, n2, n22, n23, n30, n37, n44, n51;
      wire n58, n6, n65, n7, n72, n8, n9, sum1, sum10, sum11;
      wire sum12, sum13, sum14, sum15, sum2, sum3, sum4, sum5, sum6, sum7;
      wire sum8, sum9, t1, t2, t3, t4, t5, t6, t7, t8;
      wire t9;
      sky130_fd_sc_hd__inv_1 c0 (.A(reset), .Y(n0));
      sky130_fd_sc_hd__inv_1 c1 (.A(code[1]), .Y(n1));
      sky130_fd_sc_hd__inv_1 c2 (.A(code[0]), .Y(n2));
      sky130_fd_sc_hd__nor2_1 c6 (.A(code[1]), .B(n2), .Y(n6));
      sky130_fd_sc_hd__nand2_1 c7 (.A(d_mag[0]), .B(n6), .Y(n7));
      sky130_fd_sc_hd__nor2_1 c8 (.A(acc[0]), .B(n7), .Y(n8));
      sky130_fd_sc_hd__a21oi_1 c9 (.A1(acc[0]), .A2(n7), .B1(n8), .Y(n9));
      sky130_fd_sc_hd__nor2_1 c10 (.A(reset), .B(n9), .Y(d[0]));
      sky130_fd_sc_hd__nor2_1 c11 (.A(d_sign), .B(code[2]), .Y(n10));
      // Magnitude code zero must not create a complemented zero and carry.
      // The behavioral cone already masks this sign for zero weights.
      wire add_sign;
      sky130_fd_sc_hd__a21oi_1 c12 (.A1(d_sign), .A2(code[2]), .B1(n10), .Y(add_sign));
      assign n11 = add_sign & (|code[1:0]);
      sky130_fd_sc_hd__inv_1 c13 (.A(n11), .Y(n12));
      sky130_fd_sc_hd__a21oi_1 c14 (.A1(n7), .A2(n12), .B1(n8), .Y(n13));
      sky130_fd_sc_hd__nor2_1 c17 (.A(n1), .B(code[0]), .Y(n16));
      sky130_fd_sc_hd__nor2_1 c24 (.A(n1), .B(n2), .Y(n22));
      sky130_fd_sc_hd__a22oi_1 c18 (.A1(d_mag[0]), .A2(n16), .B1(d_mag[1]), .B2(n6), .Y(n17));
      sky130_fd_sc_hd__xnor2_1 signed_1 (.A(n17), .B(n11), .Y(t1));
      sky130_fd_sc_hd__a222oi_1 c25 (.A1(d_mag[2]), .A2(n6), .B1(d_mag[1]), .B2(n16), .C1(d_mag[0]), .C2(n22), .Y(n23));
      sky130_fd_sc_hd__xnor2_1 signed_2 (.A(n23), .B(n11), .Y(t2));
      sky130_fd_sc_hd__a222oi_1 c33 (.A1(d_mag[3]), .A2(n6), .B1(d_mag[2]), .B2(n16), .C1(d_mag[1]), .C2(n22), .Y(n30));
      sky130_fd_sc_hd__xnor2_1 signed_3 (.A(n30), .B(n11), .Y(t3));
      sky130_fd_sc_hd__a222oi_1 c41 (.A1(d_mag[4]), .A2(n6), .B1(d_mag[3]), .B2(n16), .C1(d_mag[2]), .C2(n22), .Y(n37));
      sky130_fd_sc_hd__xnor2_1 signed_4 (.A(n37), .B(n11), .Y(t4));
      sky130_fd_sc_hd__a222oi_1 c49 (.A1(d_mag[5]), .A2(n6), .B1(d_mag[4]), .B2(n16), .C1(d_mag[3]), .C2(n22), .Y(n44));
      sky130_fd_sc_hd__xnor2_1 signed_5 (.A(n44), .B(n11), .Y(t5));
      sky130_fd_sc_hd__a222oi_1 c57 (.A1(d_mag[6]), .A2(n6), .B1(d_mag[5]), .B2(n16), .C1(d_mag[4]), .C2(n22), .Y(n51));
      sky130_fd_sc_hd__xnor2_1 signed_6 (.A(n51), .B(n11), .Y(t6));
      sky130_fd_sc_hd__a222oi_1 c65 (.A1(d_mag[7]), .A2(n6), .B1(d_mag[6]), .B2(n16), .C1(d_mag[5]), .C2(n22), .Y(n58));
      sky130_fd_sc_hd__xnor2_1 signed_7 (.A(n58), .B(n11), .Y(t7));
      sky130_fd_sc_hd__a22oi_1 c73 (.A1(d_mag[7]), .A2(n16), .B1(d_mag[6]), .B2(n22), .Y(n65));
      sky130_fd_sc_hd__xnor2_1 signed_8 (.A(n65), .B(n11), .Y(t8));
      sky130_fd_sc_hd__nand2_1 c81 (.A(d_mag[7]), .B(n22), .Y(n72));
      sky130_fd_sc_hd__xnor2_1 signed_9 (.A(n72), .B(n11), .Y(t9));
      sky130_fd_sc_hd__fa_1 add_1 (.A(acc[1]), .B(t1), .CIN(n13), .COUT(carry2), .SUM(sum1));
      sky130_fd_sc_hd__and2_1 clear_1 (.A(sum1), .B(n0), .X(d[1]));
      sky130_fd_sc_hd__fa_1 add_2 (.A(acc[2]), .B(t2), .CIN(carry2), .COUT(carry3), .SUM(sum2));
      sky130_fd_sc_hd__and2_1 clear_2 (.A(sum2), .B(n0), .X(d[2]));
      sky130_fd_sc_hd__fa_1 add_3 (.A(acc[3]), .B(t3), .CIN(carry3), .COUT(carry4), .SUM(sum3));
      sky130_fd_sc_hd__and2_1 clear_3 (.A(sum3), .B(n0), .X(d[3]));
      sky130_fd_sc_hd__fa_1 add_4 (.A(acc[4]), .B(t4), .CIN(carry4), .COUT(carry5), .SUM(sum4));
      sky130_fd_sc_hd__and2_1 clear_4 (.A(sum4), .B(n0), .X(d[4]));
      sky130_fd_sc_hd__fa_1 add_5 (.A(acc[5]), .B(t5), .CIN(carry5), .COUT(carry6), .SUM(sum5));
      sky130_fd_sc_hd__and2_1 clear_5 (.A(sum5), .B(n0), .X(d[5]));
      sky130_fd_sc_hd__fa_1 add_6 (.A(acc[6]), .B(t6), .CIN(carry6), .COUT(carry7), .SUM(sum6));
      sky130_fd_sc_hd__and2_1 clear_6 (.A(sum6), .B(n0), .X(d[6]));
      sky130_fd_sc_hd__fa_1 add_7 (.A(acc[7]), .B(t7), .CIN(carry7), .COUT(carry8), .SUM(sum7));
      sky130_fd_sc_hd__and2_1 clear_7 (.A(sum7), .B(n0), .X(d[7]));
      sky130_fd_sc_hd__fa_1 add_8 (.A(acc[8]), .B(t8), .CIN(carry8), .COUT(carry9), .SUM(sum8));
      sky130_fd_sc_hd__and2_1 clear_8 (.A(sum8), .B(n0), .X(d[8]));
      sky130_fd_sc_hd__fa_1 add_9 (.A(acc[9]), .B(t9), .CIN(carry9), .COUT(carry10), .SUM(sum9));
      sky130_fd_sc_hd__and2_1 clear_9 (.A(sum9), .B(n0), .X(d[9]));
      sky130_fd_sc_hd__fa_1 add_10 (.A(acc[10]), .B(n11), .CIN(carry10), .COUT(carry11), .SUM(sum10));
      sky130_fd_sc_hd__and2_1 clear_10 (.A(sum10), .B(n0), .X(d[10]));
      sky130_fd_sc_hd__fa_1 add_11 (.A(acc[11]), .B(n11), .CIN(carry11), .COUT(carry12), .SUM(sum11));
      sky130_fd_sc_hd__and2_1 clear_11 (.A(sum11), .B(n0), .X(d[11]));
      sky130_fd_sc_hd__fa_1 add_12 (.A(acc[12]), .B(n11), .CIN(carry12), .COUT(carry13), .SUM(sum12));
      sky130_fd_sc_hd__and2_1 clear_12 (.A(sum12), .B(n0), .X(d[12]));
      sky130_fd_sc_hd__fa_1 add_13 (.A(acc[13]), .B(n11), .CIN(carry13), .COUT(carry14), .SUM(sum13));
      sky130_fd_sc_hd__and2_1 clear_13 (.A(sum13), .B(n0), .X(d[13]));
      sky130_fd_sc_hd__fa_1 add_14 (.A(acc[14]), .B(n11), .CIN(carry14), .COUT(carry15), .SUM(sum14));
      sky130_fd_sc_hd__and2_1 clear_14 (.A(sum14), .B(n0), .X(d[14]));
      sky130_fd_sc_hd__fa_1 add_15 (.A(acc[15]), .B(n11), .CIN(carry15), .COUT(carry16), .SUM(sum15));
      sky130_fd_sc_hd__and2_1 clear_15 (.A(sum15), .B(n0), .X(d[15]));
    end else begin : g_rtl
`else
    if (1) begin : g_rtl
`endif
      wire s1 = ~code[1] &  code[0], s2 = code[1] & ~code[0], s4 = code[1] & code[0];
      wire neg = (code[1] | code[0]) & (code[2] ^ d_sign);
      wire [DB+1:0] m = ({DB+2{s1}} & {2'b00, d_mag}) | ({DB+2{s2}} & {1'b0, d_mag, 1'b0}) | ({DB+2{s4}} & {d_mag, 2'b00});
      wire [AW-1:0] t = {{(AW-DB-2){1'b0}}, m} ^ {AW{neg}};
      assign d = reset ? {AW{1'b0}} : acc + t + {{(AW-1){1'b0}}, neg};
    end
  endgenerate
endmodule

// one persistent PoT neuron: acc += (+-)(mag << {0,1,2}) or nothing
(* keep_hierarchy *)
module neat_fb_nrn #(parameter integer AW = 16, parameter integer DB = 8) (
  input  wire                 clk,      // gated: pulses only in add cycles of this layer
  input  wire                 reset,
  input  wire [2:0]           code,     // {sign, mag}: mag 0 -> 0, 1 -> x1, 2 -> x2, 3 -> x4
  input  wire                 d_sign,
  input  wire [DB-1:0]        d_mag,
  output reg  [AW-1:0]        acc       // two's complement; declared unsigned: this module is kept in the netlist, and
                                        // the timing tool's netlist reader does not accept signed ports
);
  wire [AW-1:0] d;
  neat_fb_nrn_cone #(.AW(AW), .DB(DB)) u_c (.acc(acc), .code(code), .d_sign(d_sign), .d_mag(d_mag), .reset(reset), .d(d));
  always @(posedge clk) acc <= d;
endmodule

// The ten most significant bits of four accumulators share a clock gate.
// When d_mag < 16 the magnitude of every increment is at most 60.
// Each upper part therefore changes by at most one modulo 1024, so a
// change always toggles bit 6. Large deltas and reset clock every part.
module neat_fb_accumulators #(parameter integer N = 96, AW = 16, DB = 8) (
  input wire clk, reset,
  input wire [3*N-1:0] code,
  input wire d_sign,
  input wire [DB-1:0] d_mag,
  output wire [AW*N-1:0] acc
);
  genvar i, g, k;
  generate
    if (AW == 16 && DB == 8) begin : g_split
      wire [16*N-1:0] next_acc;
      wire [N-1:0] crossing, low_changes;
      localparam integer LOW_PAIR = 2;
      wire [(N+LOW_PAIR-1)/LOW_PAIR-1:0] low_clock;
      // A low word changes precisely when its signed term is nonzero modulo 64.
      // A magnitude of 1, 2 or 4 leaves 6, 5 or 4 live delta bits respectively.
      wire moves1 = |d_mag[5:0];
      wire moves2 = |d_mag[4:0];
      wire moves4 = |d_mag[3:0];
      wire force_upper = reset | (|d_mag[7:4]);
      for (i = 0; i < N; i = i + 1) begin : g_low
        reg [5:0] low;
        wire [1:0] magnitude = code[3*i +: 2];
        assign low_changes[i] = ((magnitude == 2'd1) & moves1) |
                                ((magnitude == 2'd2) & moves2) |
                                ((magnitude == 2'd3) & moves4);
        neat_fb_nrn_cone #(.AW(16), .DB(8)) u_c (.acc(acc[16*i +: 16]), .code(code[3*i +: 3]),
          .d_sign(d_sign), .d_mag(d_mag), .reset(reset), .d(next_acc[16*i +: 16]));
        assign crossing[i] = acc[16*i+6] ^ next_acc[16*i+6];
        always @(posedge low_clock[i/LOW_PAIR]) low <= next_acc[16*i +: 6];
        assign acc[16*i +: 6] = low;
      end
      for (g = 0; g < (N+LOW_PAIR-1)/LOW_PAIR; g = g + 1) begin : g_low_group
        localparam integer FIRST = LOW_PAIR*g;
        localparam integer WIDTH = (N-FIRST < LOW_PAIR) ? N-FIRST : LOW_PAIR;
        `NEAT_FB_ICG(u_low_pair, clk, reset | (|low_changes[FIRST +: WIDTH]), low_clock[g])
      end
      for (g = 0; g < (N + 3) / 4; g = g + 1) begin : g_group
        localparam integer FIRST = 4*g, WIDTH = ((N - FIRST) < 4) ? (N - FIRST) : 4;
        wire upper_clk;
        wire enable_upper = force_upper | (|crossing[FIRST +: WIDTH]);
        `NEAT_FB_ICG(u_icg_upper, clk, enable_upper, upper_clk)
        for (k = FIRST; k < FIRST + WIDTH; k = k + 1) begin : g_high
          reg [9:0] high;
          always @(posedge upper_clk) high <= next_acc[16*k+6 +: 10];
          assign acc[16*k+6 +: 10] = high;
        end
      end
    end else begin : g_shared
      for (i = 0; i < N; i = i + 1) begin : g_elem
        neat_fb_nrn #(.AW(AW), .DB(DB)) u_n (.clk(clk), .reset(reset), .code(code[3*i +: 3]),
          .d_sign(d_sign), .d_mag(d_mag), .acc(acc[AW*i +: AW]));
      end
    end
  endgenerate
endmodule

// One leaky running sum: n = z + drive - decay. NEAT_SYNTH uses two rows of adders as Hyper Grey's lanes do; the low
// ZB bits of the drive are zero.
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

// Four projection channels share one pair of fast stages and one set of slow stages.
// Slots 0..3 of a step advance the two fast sums (z0, z1) of one projection each. The slots with slow = 1 follow: in
// them the slow sums (z2, z3, z4) of the projection slow_idx advance, driven by the stored output of its stage 1. A step
// serves 4 / E projections with slow slots, so that every slow sum advances once in E steps. The slow lanes read zeros in
// all other slots, and their inputs come from registers.
(* keep_hierarchy *)
module neat_fb_quad #(
  parameter integer AIB = 12, SB = 14, XS = 4, FB = 8,
  parameter integer K0 = 2, K1 = 3, K2 = 2, K3 = 3, K4 = 5,
  parameter integer M0 = 5, M1 = 4, M2 = 4, M3 = 3      // shifts from a stage's output to its feature
)(
  input  wire clk,
  input  wire reset,
  input  wire [1:0] slot,
  input  wire slow,
  input  wire [1:0] slow_idx,
  input  wire [4*AIB-1:0] drive,
  output wire [16*FB-1:0] features
);
  localparam integer W0 = SB + K0, W1 = SB + K1, W2 = SB + K2, W3 = SB + K3, W4 = SB + K4;
  localparam integer FBITS = W0 + W1, SBITS = W2 + W3 + W4;
  function automatic [FB-1:0] q8;                     // sat_FB((s + 2^(m-1)) >>> m)
    input signed [SB-1:0] s; input integer m;
    reg signed [31:0] t;
    begin
      t = (s + (1 <<< (m - 1))) >>> m;
      if (t > (1 <<< (FB - 1)) - 1) q8 = (1 <<< (FB - 1)) - 1;
      else if (t < -(1 <<< (FB - 1))) q8 = -(1 <<< (FB - 1));
      else q8 = t[FB-1:0];
    end
  endfunction
  // ---- fast stages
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
  // ---- slow stages: both cascaded ones and the slowest, all from the stored output of stage 1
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
    `NEAT_FB_ICG(u_icg_fast, clk, reset | (~slow & (slot == i)), fast_clk)
    `NEAT_FB_ICG(u_icg_slow, clk, reset | pick[i], slow_clk)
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
  parameter integer NIN = 96, P = `NEAT_FB_P, H1 = `NEAT_FB_H1, H2 = `NEAT_FB_H2,
  parameter integer WB = 4,                           // bits of a weight of the input matrix
  parameter integer AIB = `NEAT_FB_AIB, SB = `NEAT_FB_SB, XS = `NEAT_FB_XS, FB = 8,
  parameter integer LD = `NEAT_FB_LD, LE = `NEAT_FB_LE,   // a step takes about 2^LD bins; slow stages every 2^LE steps
  parameter integer ACT0 = `NEAT_FB_ACT0,             // the activity count of the second bank after reset
  parameter integer AW1 = 16, AW2 = 16, HS = 4, HB = 7,
  parameter integer UB = 24,
  parameter integer DB0 = `NEAT_FB_DB0, DB1 = `NEAT_FB_DB1,   // dead-bands of the feature blocks G0, G1, G3, LP:
  parameter integer DB2 = `NEAT_FB_DB2, DB3 = `NEAT_FB_DB3    // the smallest change of a feature that is sent to layer 1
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
  output wire        out_valid,   // one cycle per bin when the final dot products are available
  output wire [6*UB-1:0] dots,     // low to high: u0x, u0y, u3x, u3y, u5x, u5y
  output wire clk_req,
  output wire [HB*H2-1:0] forest_state
);
  localparam integer F = 4 * P;                       // features
  localparam integer NA1 = (F + 15) / 16, NA2 = (H1 + 15) / 16, NAI = (NIN + 15) / 16;
  localparam integer WPR = (P * WB + 31) / 32;        // configuration words per row of the input matrix
  localparam integer NR = NIN + 1;                    // rows of the input matrix: the channels, then the tick
  localparam integer NWI = NR * WPR;                  // words of the input matrix
  localparam integer NRO = (48 * H2 + 31) / 32;       // words of the read-out bytes
  localparam integer NCW = NWI + NRO;
  localparam [2:0] F_IDLE = 0, F_FILT = 1, F_LD1 = 2, F_RUN1 = 3, F_CM1 = 4, F_RUN2 = 5, F_CM2 = 6, F_RUN3 = 7;
  reg  [2:0] st;                                      // written on core_clk
  reg        f_out;                                   // the output cycle (commit of h2)
  reg        f_tick;                                  // the cycle after the tick: its row is added; a bin without a step ends here
  reg        rq_in, rq1, rq2, rq3;                    // a row / product is added at the next edge

  // ------------------------------------------------ always-on domain (clk), as in rtl/neat_snn.v
  reg        en_r, tick_r;                            // the two registers on the ungated clock
  wire       en_q, tick_q;                            // the same a few ns later (hold, rtl/neat_hold.v)
  neat_hold u_h_en   (.a(en_r),   .y(en_q));
  neat_hold u_h_tick (.a(tick_r), .y(tick_q));
  wire       idle      = (st == F_IDLE) & ~f_out & ~f_tick;
  wire       tick_now  = tick | tick_q;
  wire       start     = idle & tick_now;             // the core takes the tick at this clock edge, if it is clocked
  wire       tick_take = start & en_q;
  wire       en_d = reset | ev_valid | tick | tick_q | ~idle | rq_in;
  always @(posedge clk) begin
    en_r <= en_d;
    if (reset) tick_r <= 1'b0;
    else if (tick_take) tick_r <= 1'b0;
    else if (tick) tick_r <= 1'b1;                    // the tick is latched until the core is clocked
  end
  assign clk_req = en_d | en_q;
  wire core_clk;
  `NEAT_FB_ICG(u_icg_core, clk, en_q, core_clk)

  // ------------------------------------------------ configuration: the input matrix and the read-out bytes
  // The outer write clock stays off during inference. A local gate can
  // replace the write enable of a complete 80-bit row or 32-bit output
  // word. A sibling gate clocks the stager on all other writes.
  assign cfg_ready = 1'b1;
  // KS^2: Hyper Grey's two-level gating is kept (write gate u_icg_wr, then the stager, row and word gates), which
  // matches the two levels (u_icg_core, u_icg_ain) of the registers the rows feed. What broke hold was one gate per
  // whole row: its flops sit across the die, so its clock net was long and late (-0.79 ns after routing). The rows
  // now have one gate per lane quad, whose flops sit together.
  wire wr_clk;
  `NEAT_FB_ICG(u_icg_wr, clk, cfg_valid, wr_clk)
  wire [NR-1:0] row_we;                               // the word on the port is the last word of row r
  reg  [32*(WPR-1)-1:0] stg;                          // the words before the one on the port, newest in the low bits
  wire stage_clk;
  `NEAT_FB_ICG(u_icg_stage, wr_clk, ~(|row_we), stage_clk)
  always @(posedge stage_clk) stg <= {stg, cfg_data};   // keeps the low 32 * (WPR - 1) bits
  wire [32*WPR-1:0] row_d;                            // a row as the image holds it: word 0 in the low bits
  genvar gs;
  generate for (gs = 0; gs < WPR - 1; gs = gs + 1) begin : g_rd
    assign row_d[32*gs +: 32] = stg[32*(WPR-2-gs) +: 32];
  end endgenerate
  assign row_d[32*(WPR-1) +: 32] = cfg_data;
  `include "neat_fb_masks.vh"
  wire [P*WB-1:0] row_q [0:127];                      // row 96: the tick; rows 97 to 127 read as zero
  genvar ga;
  generate for (ga = 0; ga < 128; ga = ga + 1) begin : g_row
    if (ga < NR) begin : g_r
      assign row_we[ga] = (cfg_addr == WPR * ga + WPR - 1);
      wire row_en = row_we[ga];                       // KS^2: one gate per row and lane quad, under wr_clk
      wire [P*WB-1:0] rq_all;
      assign row_q[ga] = rq_all;
      localparam [P*WB-1:0] ROW_VAR = WIN_VAR[P*WB*ga +: P*WB];
      localparam [P*WB-1:0] ROW_FIXED = WIN_FIXED[P*WB*ga +: P*WB];
      genvar gq;
      for (gq = 0; gq < P / 4; gq = gq + 1) begin : g_q
        localparam integer OFFSET = 4*WB*gq;
        wire quad_clk;
        if (|ROW_VAR[OFFSET +: 4*WB]) begin : g_write_clk
          `NEAT_FB_ICG(u_icg_row, wr_clk, row_en, quad_clk)
        end else begin : g_fixed_clk
          assign quad_clk = 1'b0;
        end
        genvar gb;
        for (gb = 0; gb < 4*WB; gb = gb + 1) begin : g_bit
          if (ROW_VAR[OFFSET + gb]) begin : g_write
            reg q;
            always @(posedge quad_clk) q <= row_d[4*WB*gq + gb];
            assign rq_all[4*WB*gq + gb] = q;
          end else begin : g_fixed
            assign rq_all[4*WB*gq + gb] = ROW_FIXED[OFFSET + gb];
          end
        end
      end
    end else begin : g_z
      assign row_q[ga] = {(P*WB){1'b0}};
    end
  end endgenerate
  // The last word of the tick row also holds the bank's activity threshold for the session.
  wire th_clk;
  `NEAT_FB_ICG(u_icg_th, wr_clk, row_we[NIN], th_clk)
  reg [7:0] th;
  always @(posedge th_clk) th <= row_d[P*WB +: 8];
  wire [32*NRO-1:0] cfg_ro;
  generate for (ga = 0; ga < NRO; ga = ga + 1) begin : g_cw
    localparam [31:0] WORD_VAR = RO_VAR[32*ga +: 32];
    localparam [31:0] WORD_FIXED = RO_FIXED[32*ga +: 32];
    wire word_clk;
    if (|WORD_VAR) begin : g_write_clk
      wire word_we = (cfg_addr == NWI + ga);
      `NEAT_FB_ICG(u_icg_word, wr_clk, word_we, word_clk)
    end else begin : g_fixed_clk
      assign word_clk = 1'b0;
    end
    genvar gb;
    for (gb = 0; gb < 32; gb = gb + 1) begin : g_bit
      if (WORD_VAR[gb]) begin : g_write
        reg q;
        always @(posedge word_clk) q <= cfg_data[gb];
        assign cfg_ro[32*ga + gb] = q;
      end else begin : g_fixed
        assign cfg_ro[32*ga + gb] = WORD_FIXED[gb];
      end
    end
  end endgenerate
  wire [H2*48-1:0] ro_w = cfg_ro[0 +: H2*48];         // neuron k: {w5y, w5x, w3y, w3x, w0y, w0x}

  // ------------------------------------------------ input projection: 20 sums, the session's 4-bit weights
  // A shared one-hot decoder selects a row from the registered channel.
  // After reset, and for a channel above 95, the selected row is one of the empty ones.
  assign ev_ready = idle & en_q & ~tick_q;
  wire   ev_take  = ev_valid & ev_ready & ev_ok;      // an event is accepted at this edge
  reg  [6:0] ch_q;
  wire c_in_clk, a_in_clk;
  // The tick selects row NIN, which is added once per bin like the row of one more event.
  `NEAT_FB_ICG(u_icg_cin, core_clk, reset | ev_take | start, c_in_clk)
  always @(posedge c_in_clk) ch_q <= reset ? 7'd127 : start ? NIN : ev_ch;
  wire [NR-1:0] row_selected;
  wire [P*WB-1:0] w_in;
  genvar rd, cd;
  generate for (rd = 0; rd < NR; rd = rd + 1) begin : g_select
    assign row_selected[rd] = (ch_q == rd);
  end
  for (cd = 0; cd < P*WB; cd = cd + 1) begin : g_column
    wire [NR-1:0] selected_bits;
    for (rd = 0; rd < NR; rd = rd + 1) begin : g_column_row
      assign selected_bits[rd] = row_selected[rd] & row_q[rd][cd];
    end
    assign w_in[cd] = |selected_bits;
  end endgenerate
  // Activity-paced steps: act counts the accepted events. When a tick finds act at the threshold or above, the bank
  // steps and the threshold is subtracted; otherwise the bank holds everything but the input sums, which keep adding up.
  // Nothing here counts bins: the pace follows the input. The banks start with different counts, so that they rarely
  // step in the same bin. A step takes four fast slots and 4 / 2^LE slow ones.
  localparam integer SLOTS = 4 + (4 >> LE);
  reg [7:0] act;
  wire step_now = (act >= th);                        // read in the f_tick cycle
  wire act_clk;
  `NEAT_FB_ICG(u_icg_act, core_clk, reset | ev_take | (f_tick & step_now), act_clk)
  always @(posedge act_clk)
    act <= reset ? (BANK_B ? ACT0 : 0) : f_tick ? act - th : act + {7'd0, ~&act};
  reg [LE:0] turn;                                    // steps since reset, modulo 2^(LE+1): whose slow stages move
  reg [2:0] slot;
  wire filt = (st == F_FILT);
  wire slow = filt & slot[2];
  wire [1:0] slow_idx;
  generate if (LE >= 2) assign slow_idx = turn[1:0];
  else if (LE == 1) assign slow_idx = {slot[0], turn[0]};
  else assign slow_idx = slot[1:0]; endgenerate
  wire last_slot = filt & (slot == SLOTS - 1);
  `NEAT_FB_ICG(u_icg_ain, core_clk, reset | rq_in | last_slot, a_in_clk)
  wire [AIB*P-1:0] x_iso;
  wire [AIB*P-1:0] projections;
  wire clear_projection = reset | filt;
  genvar gc;
  generate if (AIB > WB && P % 4 == 0) begin : g_projection_split
    wire [P-1:0] crosses;
    for (genvar q = 0; q < P / 4; q = q + 1) begin : g_quad_projection
      wire high_clock;
      `NEAT_FB_ICG(u_high, a_in_clk, clear_projection | (|crosses[4*q +: 4]), high_clock)
      for (genvar i = 0; i < 4; i = i + 1) begin : g_projection
        localparam integer CH = 4*q + i;
        localparam integer UPPER = AIB - WB;
        wire [WB-1:0] weight = w_in[WB*CH +: WB];
        reg [WB-1:0] low;
        reg [UPPER-1:0] high;
        wire [WB:0] low_sum = {1'b0, low} + {1'b0, weight};
        wire [UPPER:0] toggle;
        wire [UPPER-1:0] next_high;
        assign toggle[0] = low_sum[WB] ^ weight[WB-1];
        assign crosses[CH] = toggle[0];
        for (genvar bit_id = 0; bit_id < UPPER; bit_id = bit_id + 1) begin : g_upper_bit
          assign next_high[bit_id] = high[bit_id] ^ toggle[bit_id];
          assign toggle[bit_id+1] = toggle[bit_id] & (high[bit_id] ^ weight[WB-1]);
        end
        always @(posedge a_in_clk) low <= clear_projection ? {WB{1'b0}} : low_sum[WB-1:0];
        always @(posedge high_clock) high <= clear_projection ? {UPPER{1'b0}} : next_high;
        assign projections[AIB*CH +: AIB] = {high, low};
      end
    end
  end else begin : g_projection_full
    for (genvar i = 0; i < P; i = i + 1) begin : g_projection
      reg [AIB-1:0] a;
      always @(posedge a_in_clk)
        a <= clear_projection ? {AIB{1'b0}} : a + {{(AIB-WB){w_in[WB*i+WB-1]}}, w_in[WB*i +: WB]};
      assign projections[AIB*i +: AIB] = a;
    end
  end endgenerate
  assign x_iso = projections & {AIB*P{filt & ~slot[2]}};
  // Five parallel lanes update four successive projections each.
  wire f_clk;
  `NEAT_FB_ICG(u_icg_f, core_clk, reset | filt, f_clk)
  always @(posedge f_clk) slot <= (reset | last_slot) ? 3'd0 : slot + 3'd1;
  wire [FB*F-1:0] fq;
  genvar row, tap;
  generate for (gc=0; gc<P/4; gc=gc+1) begin : g_fch
    wire [16*FB-1:0] values;
    neat_fb_quad #(.AIB(AIB), .SB(SB), .XS(XS), .FB(FB),
      .K0(3 - LD), .K1(4 - LD), .K2(5 - LD - LE), .K3(6 - LD - LE), .K4(8 - LD - LE),
      .M0(XS + LD), .M1(XS + LD - 1), .M2(XS + LD - 1), .M3(XS + LD - 2)) u_quad (
      .clk(f_clk), .reset(reset), .slot(slot[1:0]), .slow(slow), .slow_idx(slow_idx),
      .drive(x_iso[4*AIB*gc +: 4*AIB]), .features(values));
    for (row=0; row<4; row=row+1) begin : g_row
      for (tap=0; tap<4; tap=tap+1) begin : g_feature
        assign fq[FB*(tap*P+4*gc+row) +: FB] = values[FB*(4*row+tap) +: FB];
      end
    end
  end endgenerate
  // the last sent features (what L1 holds): committed once per bin, in F_CM1.
  // Ours: a dead-band per feature block (DB0..DB3, in the order G0, G1, G3, LP). A feature of a block with dead-band
  // n > 1 is sent only when it differs from the last sent value by n or more, and only then is the sent value
  // replaced; with n = 1 every change is sent, as in smallwave's circuit. nz_f does not change between F_LD1, where the
  // pending mask takes it, and F_CM1, where ft takes the sent features: fq and ft are both constant in between.
  wire [FB*F-1:0] ft;
  wire [FB*F-1:0] ft_d;
  wire [F-1:0] nz_f;
  neat_fb_snapshot #(.N(F), .BITS(FB)) u_ft_snapshot (
    .clk(core_clk), .reset(reset), .commit(st == F_CM1), .changed(nz_f), .value(ft_d), .snapshot(ft));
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

  // ------------------------------------------------ shared pending mask, lowest first (6 blocks of 16, gated)
  localparam integer NP = (H1 > F ? H1 : F);
  localparam integer NPB = (NP + 15) / 16;
  reg  [NP-1:0] pend;
  wire [NP-1:0] grant = pend & (~pend + 1'b1);
  wire          any   = |pend;
  wire run1 = (st == F_RUN1), run2 = (st == F_RUN2), run3 = (st == F_RUN3);
  wire take = (run1 | run2 | run3) & any;
  wire [H1-1:0] nz_h1;
  wire [H2-1:0] nz_h2;
  wire [NP-1:0] pend_ld = (st == F_LD1) ? {{(NP-F){1'b0}}, nz_f} : (st == F_CM1) ? {{(NP-H1){1'b0}}, nz_h1} :
                                                                     {{(NP-H2){1'b0}}, nz_h2};
  wire ld = (st == F_LD1) | (st == F_CM1) | (st == F_CM2);
  genvar gp;
  generate for (gp = 0; gp < NPB; gp = gp + 1) begin : g_pend
    localparam integer LO = 16 * gp, W = (NP - LO < 16) ? NP - LO : 16;
    wire p_clk;
    `NEAT_FB_ICG(u_icg_p, core_clk, reset | ld | (take & (|grant[LO +: W])), p_clk)
    always @(posedge p_clk) pend[LO +: W] <= reset ? {W{1'b0}} : ld ? pend_ld[LO +: W] : (pend[LO +: W] & ~grant[LO +: W]);
  end endgenerate

  // ------------------------------------------------ L1: row = changed feature j, delta = f[j] - ft[j]
  wire [F-1:0] g1 = grant[F-1:0] & {F{run1}};         // isolated grant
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
  // L2: row = changed h1 neuron k, delta = h1[k] - h1o[k] (h1 in 0..127)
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
  // registered one-hot row codes and the broadcast change (sign, magnitude), one register set per layer
  reg  [NA1-1:0] ra1; reg [15:0] rb1; reg ds1; reg [FB-1:0] dm1;
  reg  [NA2-1:0] ra2; reg [15:0] rb2; reg ds2; reg [FB-1:0] dm2;
  reg  [NA1-1:0] ra1_d; reg [15:0] rb1_d; reg [NA2-1:0] ra2_d; reg [15:0] rb2_d;
  always @* begin
    ra1_d = 0; rb1_d = 0; ra2_d = 0; rb2_d = 0;
    for (i = 0; i < F; i = i + 1)  if (g1[i]) begin ra1_d[i / 16] = 1'b1; rb1_d[i % 16] = 1'b1; end
    for (i = 0; i < H1; i = i + 1) if (g2[i]) begin ra2_d[i / 16] = 1'b1; rb2_d[i % 16] = 1'b1; end
  end
  wire r1_clk, r2_clk;
  `NEAT_FB_ICG(u_icg_r1, core_clk, reset | (run1 & any), r1_clk)
  `NEAT_FB_ICG(u_icg_r2, core_clk, reset | (run2 & any), r2_clk)
  always @(posedge r1_clk) begin
    ra1 <= reset ? 0 : ra1_d; rb1 <= reset ? 0 : rb1_d;
    ds1 <= reset ? 1'b0 : dd1[FB]; dm1 <= reset ? 0 : (dd1[FB] ? -dd1[FB-1:0] : dd1[FB-1:0]);
  end
  always @(posedge r2_clk) begin
    ra2 <= reset ? 0 : ra2_d; rb2 <= reset ? 0 : rb2_d;
    ds2 <= reset ? 1'b0 : dd2[HB]; dm2 <= reset ? 0 : {{(FB-HB){1'b0}}, (dd2[HB] ? -dd2[HB-1:0] : dd2[HB-1:0])};
  end
  wire [3*H1-1:0] code1;
  wire [3*H2-1:0] code2;
  generate if (BANK_B) begin : g_rom_b
    neat_fb2_rom_l1 u_r1 (.ra(ra1), .rb(rb1), .w(code1));
    neat_fb2_rom_l2 u_r2 (.ra(ra2), .rb(rb2), .w(code2));
  end else begin : g_rom_a
    neat_fb_rom_l1 u_r1 (.ra(ra1), .rb(rb1), .w(code1));
    neat_fb_rom_l2 u_r2 (.ra(ra2), .rb(rb2), .w(code2));
  end endgenerate
  wire m1_clk, m2_clk;
  `NEAT_FB_ICG(u_icg_m1, core_clk, reset | rq1, m1_clk)
  wire [AW1*H1-1:0] acc1;
  neat_fb_accumulators #(.N(H1), .AW(AW1), .DB(FB)) u_acc1 (
    .clk(m1_clk), .reset(reset), .code(code1), .d_sign(ds1), .d_mag(dm1), .acc(acc1));
  `NEAT_FB_ICG(u_icg_m2, core_clk, reset | rq2, m2_clk)
  wire [AW2*H2-1:0] acc2;
  neat_fb_accumulators #(.N(H2), .AW(AW2), .DB(FB)) u_acc2 (
    .clk(m2_clk), .reset(reset), .code(code2), .d_sign(ds2), .d_mag(dm2), .acc(acc2));
  // ReLU with operand isolation: the logic sees the sums only while the next layer reads them
  wire iso1 = (st == F_CM1) | run2 | (st == F_CM2);
  wire iso2 = (st == F_CM2) | run3 | f_out;
  function automatic [HB-1:0] relu;
    input signed [AW1-1:0] a;
    reg [AW1-1:0] t;
    begin
      t = a + (1 << (HS - 1));
      if (a[AW1-1]) relu = 0;
      else if (|(t[AW1-1:0] >> (HS + HB))) relu = {HB{1'b1}};
      else relu = t[HS +: HB];
    end
  endfunction
  // Round layer one directly to even steps before saturation.
  function automatic [HB-1:0] coarse_relu;
    input signed [AW1-1:0] a;
    reg [AW1-1:0] t;
    begin
      t = a + (1 << HS);
      if (a[AW1-1]) coarse_relu = 0;
      else if (|(t >> (HS+HB))) coarse_relu = {HB{1'b1}};
      else coarse_relu = {t[HS+1 +: HB-1], 1'b0};
    end
  endfunction
  neat_fb_snapshot #(.N(H1), .BITS(HB)) u_h1_snapshot (
    .clk(core_clk), .reset(reset), .commit(st == F_CM2), .changed(nz_h1), .value(h1), .snapshot(h1o_w));
  genvar gk;
  generate for (gk = 0; gk < H1; gk = gk + 1) begin : g_l1
    wire signed [AW1-1:0] a = acc1[AW1*gk +: AW1];
    assign h1[HB*gk +: HB] = coarse_relu(a & {AW1{iso1}});
    assign nz_h1[gk] = (h1[HB*gk +: HB] != h1o_w[HB*gk +: HB]);
  end endgenerate
  wire [HB*H2-1:0] h2, h2o_w;
  assign forest_state = h2o_w;
  neat_fb_snapshot #(.N(H2), .BITS(HB)) u_h2_snapshot (
    .clk(core_clk), .reset(reset), .commit(f_out), .changed(nz_h2), .value(h2), .snapshot(h2o_w));
  generate for (gk = 0; gk < H2; gk = gk + 1) begin : g_l2
    wire signed [AW2-1:0] a = acc2[AW2*gk +: AW2];
    assign h2[HB*gk +: HB] = relu(a & {AW2{iso2}});
    assign nz_h2[gk] = (h2[HB*gk +: HB] != h2o_w[HB*gk +: HB]);
  end endgenerate

  // ------------------------------------------------ read-out: 3 taps x 2 axes, products of the changed h2
  wire [H2-1:0] g3 = grant[H2-1:0] & {H2{run3}};
  reg  [HB-1:0] s3h, s3o;
  reg  [47:0]   s3w;
  localparam [7:0] LZM = 8'hFF << `NEAT_FB_LZ;       // the read-out weights are multiples of 2^`NEAT_FB_LZ: no flip-flops for their low bits
  always @* begin
    s3h = 0; s3o = 0; s3w = 0;
    for (i = 0; i < H2; i = i + 1) begin
      s3h = s3h | (h2[HB*i +: HB]    & {HB{g3[i]}});
      s3o = s3o | (h2o_w[HB*i +: HB] & {HB{g3[i]}});
      s3w = s3w | (ro_w[48*i +: 48]  & {6{LZM}} & {48{g3[i]}});
    end
  end
  wire p_clk3, u_clk;
  `NEAT_FB_ICG(u_icg_p3, core_clk, reset | (run3 & any), p_clk3)
  reg signed [HB:0] pd;                               // the change of the selected h2
  reg [47:0] pw;                                      // its six read-out weights
  always @(posedge p_clk3) begin
    pd <= reset ? 0 : $signed({1'b0, s3h}) - $signed({1'b0, s3o});
    pw <= reset ? 0 : s3w;
  end
  `NEAT_FB_ICG(u_icg_u, core_clk, reset | rq3, u_clk)
  genvar gt;
  generate for (gt = 0; gt < 6; gt = gt + 1) begin : g_u
    localparam integer LZ = `NEAT_FB_LZ;
    localparam integer PW = HB + 9 - LZ, OW = UB - LZ;
    wire signed [7-LZ:0] weight = pw[8*gt+LZ +: 8-LZ];
    wire signed [PW-1:0] product = pd * weight;
    wire tap_clock;
    // The legacy tap is a multiple of 2^LZ after reset and every addition.
    // A zero coefficient leaves all its state bits unchanged.
    `NEAT_FB_ICG(u_tap, u_clk, reset | (|weight), tap_clock)
    reg signed [OW-1:0] ur;
    always @(posedge tap_clock) ur <= reset ? {OW{1'b0}} : ur + {{(OW-PW){product[PW-1]}}, product};
    assign dots[UB*gt +: UB] = {ur, {LZ{1'b0}}};
  end endgenerate

  // ------------------------------------------------ control (core_clk)
  always @(posedge core_clk) begin
    if (reset) begin
      st <= F_IDLE; f_out <= 1'b0; f_tick <= 1'b0; turn <= 0; rq_in <= 1'b0; rq1 <= 1'b0; rq2 <= 1'b0; rq3 <= 1'b0;
    end else begin
      rq_in <= ev_take | start;
      rq1 <= run1 & any; rq2 <= run2 & any; rq3 <= run3 & any;
      f_out <= 1'b0; f_tick <= start;
      if (f_out) turn <= turn + 1'b1;
      case (st)
        F_IDLE: if (f_tick & step_now) st <= F_FILT;  // the tick's row is added at this edge too
        F_FILT: if (last_slot) st <= F_LD1;
        F_LD1:  st <= F_RUN1;
        F_RUN1: if (!any) st <= F_CM1;                // the last row is added at this edge
        F_CM1:  st <= F_RUN2;                         // ft = f; pend = changed h1
        F_RUN2: if (!any) st <= F_CM2;
        F_CM2:  st <= F_RUN3;                         // h1o = h1; pend = changed h2
        F_RUN3: if (!any) begin st <= F_IDLE; f_out <= 1'b1; end   // the last product is added at this edge
        default: st <= F_IDLE;
      endcase
    end
  end
  assign out_valid = f_out | (f_tick & ~step_now);
endmodule

// The projection networks maintain separate dot products. Sum those signed values before updating their shared
// integrators so right shifts round only once. The controller commits once all branches have finished the bin.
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
  // Two banks of 48 activations (0..127) with signed 8-bit coefficients produce dot products of magnitude
  // at most 1,560,576. The coupled dot products and 128-bin integrator fit in the existing head widths.
  localparam integer YB = UB + 5;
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

  wire o_clk;
  `NEAT_FB_ICG(u_icg_o, clk, reset | commit, o_clk)
  reg signed [YB-1:0] z3x, z3y, z5x, z5y;
  always @(posedge o_clk) begin
    if (reset) begin z3x <= 0; z3y <= 0; z5x <= 0; z5y <= 0; end
    else begin
      z3x <= z3x - (z3x >>> RK3) + u[2]; z3y <= z3y - (z3y >>> RK3) + u[3];
      z5x <= z5x - (z5x >>> RK5) + u[4]; z5y <= z5y - (z5y >>> RK5) + u[5];
    end
  end
  wire signed [YB-1:0] yx = (u[0] >>> S0) + (z3x >>> S3) + (z5x >>> S5);
  wire signed [YB-1:0] yy = (u[1] >>> S0) + (z3y >>> S3) + (z5y >>> S5);

  // Output and mean are clocked once per bin, after the integrator update.
  wire o2_clk;
  `NEAT_FB_ICG(u_icg_o2, clk, reset | hp_pending, o2_clk)
  reg  signed [YB:0] ox, oy;
  generate if (HP > 0) begin : g_hp
    reg  signed [YB+HP-1:0] lpx, lpy;
    wire signed [YB+HP-1:0] mx = lpx >>> HP;
    wire signed [YB+HP-1:0] my = lpy >>> HP;
    wire signed [YB:0] hx = {yx[YB-1], yx} - mx[YB:0];
    wire signed [YB:0] hy = {yy[YB-1], yy} - my[YB:0];
    always @(posedge o2_clk) begin
      if (reset) begin lpx <= {(YB+HP){1'b0}}; lpy <= {(YB+HP){1'b0}}; ox <= {(YB+1){1'b0}}; oy <= {(YB+1){1'b0}}; end
      else begin
        lpx <= lpx + {{(HP-1){hx[YB]}}, hx};
        lpy <= lpy + {{(HP-1){hy[YB]}}, hy};
        ox <= hx; oy <= hy;
      end
    end
  end else begin : g_nohp
    always @(posedge o2_clk) begin
      if (reset) begin ox <= {(YB+1){1'b0}}; oy <= {(YB+1){1'b0}}; end
      else begin ox <= {yx[YB-1], yx}; oy <= {yy[YB-1], yy}; end
    end
  end endgenerate
  assign out_x = {{(31-YB){ox[YB]}}, ox};
  assign out_y = {{(31-YB){oy[YB]}}, oy};
endmodule

// At a commit, each clear mask bit means that value already equals the
// saved snapshot. Gate groups of four such writes at the original commit edge.
module neat_fb_snapshot #(parameter integer N = 4, parameter integer BITS = 8) (
  input  wire              clk,
  input  wire              reset,
  input  wire              commit,
  input  wire [N-1:0]      changed,
  input  wire [N*BITS-1:0] value,
  output reg  [N*BITS-1:0] snapshot
);
  localparam integer GROUP = 4;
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
