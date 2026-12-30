`timescale 1ns/1ps
// A chain of N delay cells for hold time: y follows a some nanoseconds later. In RTL simulation it is a wire. Under
// synthesis (NEAT_SYNTH, defined by the flow) it is N cells sky130_fd_sc_hd__dlygate4sd3_1 in series.
module neat_hold #(parameter integer N = 6) (input wire a, output wire y);
`ifdef NEAT_SYNTH
  wire [N:0] t;
  assign t[0] = a;
  genvar g;
  generate
    for (g = 0; g < N; g = g + 1) begin : g_d
      sky130_fd_sc_hd__dlygate4sd3_1 u_d (.A(t[g]), .X(t[g+1]));
    end
  endgenerate
  assign y = t[N];
`else
  assign y = a;
`endif
endmodule
