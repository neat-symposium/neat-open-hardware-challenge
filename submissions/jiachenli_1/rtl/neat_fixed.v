`include "neat_config.vh"
`include "neat_weights.vh"
// The fixed layers: h = relu(U q + b), limited to 8 bits, and y = A h. Plain logic, without clock or registers.
//
// The weights are 4-bit codes from the generated file neat_weights.vh, a sign and a magnitude as in neat_decoder.v. The
// inputs of a sum are taken as unsigned numbers, and the input of a negative weight is inverted, so that no term needs
// a sign extension: with u = q + 128 and ~u = 255 - u,
//   w q = |w| u - 128 |w|   for w > 0,        w q = |w| ~u - 127 |w|   for w < 0,
// and for the read-out, whose inputs h are not negative,
//   w h = |w| h             for w > 0,        w h = |w| ~h - 255 |w|   for w < 0.
// The pipeline adds these constants up, once per sum: NEAT_ZC holds them with b, NEAT_YC those of the read-out.
module neat_fixed #(parameter integer NQ = 32, parameter integer H = 16) (
  input  wire [8*NQ-1:0] q,                  // signed, 8 bits each
  output wire [31:0]     y0,
  output wire [31:0]     y1
);
  localparam integer ZB = `NEAT_ZB;          // bits of a hidden sum, enough for its largest possible value
  localparam integer YB = `NEAT_YB;          // bits of an output, likewise
  localparam [4*NQ*H-1:0] U  = `NEAT_U;      // unit j, input i at bit 4 * (j * NQ + i)
  localparam [ZB*H-1:0]   ZC = `NEAT_ZC;
  localparam [8*H-1:0]    A  = `NEAT_A;      // axis x, then axis y: unit j at bit 4 * j
  localparam [2*YB-1:0]   YC = `NEAT_YC;

  wire [8*NQ-1:0] u = q ^ {NQ{8'h80}};       // q + 128
  wire [8*H-1:0]  h;
  wire [2*YB-1:0] y;
  genvar j;
  generate
    for (j = 0; j < H; j = j + 1) begin : g_unit
      wire [ZB-1:0] z;
      neat_sum #(.N(NQ), .OB(ZB), .W(U[4*NQ*j +: 4*NQ]), .C(ZC[ZB*j +: ZB])) u_sum (.x(u), .y(z));
      // z is signed: 0 below zero, 255 above 2047, z / 8 between
      assign h[8*j +: 8] = z[ZB-1] ? 8'd0 : (|z[ZB-2:11]) ? 8'd255 : z[10:3];
    end
    for (j = 0; j < 2; j = j + 1) begin : g_axis
      neat_sum #(.N(H), .OB(YB), .W(A[4*H*j +: 4*H]), .C(YC[YB*j +: YB])) u_sum (.x(h), .y(y[YB*j +: YB]));
    end
  endgenerate
  assign y0 = {{(32-YB){y[YB-1]}},   y[0 +: YB]};
  assign y1 = {{(32-YB){y[2*YB-1]}}, y[YB +: YB]};
endmodule

// y = C + the sum of |w| x (w > 0) and |w| ~x (w < 0) over the N unsigned inputs of 8 bits, modulo 2^OB. The weights are
// constants, so the synthesis sees one plain sum of at most two shifted copies of every input.
(* keep_hierarchy *)
module neat_sum #(parameter integer N = 32, parameter integer OB = 14,
                  parameter [4*N-1:0] W = 0, parameter [OB-1:0] C = 0) (
  input  wire [8*N-1:0] x,
  output wire [OB-1:0]  y
);
  wire [OB-1:0] t [0:2*N];                   // the running sum
  assign t[0] = C;
  assign y    = t[2*N];
  genvar i;
  generate
    for (i = 0; i < N; i = i + 1) begin : g_input
      localparam [3:0]   CODE = W[4*i +: 4];
      localparam integer E    = CODE[2:1];   // the magnitude: 0 or 1, else 2^E, and half as much again if CODE[0]
      wire [OB-1:0] v = x[8*i +: 8] ^ {8{CODE[3]}};
      if (CODE[2:0] != 0)    assign t[2*i+1] = t[2*i] + (v << E);
      else                   assign t[2*i+1] = t[2*i];
      if (CODE[0] && E != 0) assign t[2*i+2] = t[2*i+1] + (v << (E - 1));
      else                   assign t[2*i+2] = t[2*i+1];
    end
  endgenerate
endmodule
