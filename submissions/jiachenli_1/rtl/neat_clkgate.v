`timescale 1ns/1ps
// The clock gate in simulation: the behaviour of the sky130 cell sky130_fd_sc_hd__dlclkp, whose enable is latched while
// the clock is low. Under synthesis (NEAT_SYNTH) neat_decoder.v places the cell itself and this file is empty.
// Taken from the baseline of the challenge (Apache-2.0).
`ifndef NEAT_SYNTH
module neat_clkgate (input wire clk, input wire en, output wire gclk);
  reg en_l;
  always @* if (!clk) en_l = en;
  assign gclk = clk & en_l;
endmodule
`endif
