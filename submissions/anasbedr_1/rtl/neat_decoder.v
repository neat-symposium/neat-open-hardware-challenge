// TwinTrace. Port protocol and event handling adapted from NEAT submission_template (Apache-2.0).
// Four independently fitted signed coefficients per electrode. One extra delayed pole per axis.
`include "neat_config.vh"
module neat_decoder (
  input wire clk, reset, cfg_valid,
  output wire cfg_ready,
  input wire [15:0] cfg_addr,
  input wire [31:0] cfg_data,
  input wire ev_valid,
  output wire ev_ready,
  input wire [6:0] ev_ch,
  input wire tick,
  output reg out_valid,
  output wire [31:0] out_x, out_y,
  output wire clk_req
);
  localparam KF = `FAST_SHIFT;
  localparam KS = `SLOW_SHIFT;
  // Two complete address spaces prevent undriven read-mux inputs for channels 96..127.
  reg [31:0] bank_lo [0:63];
  reg [31:0] bank_hi [0:31];
  always @(posedge clk) begin
    if (cfg_valid && cfg_addr < 16'd64)
      bank_lo[cfg_addr[5:0]] <= cfg_data;
    if (cfg_valid && cfg_addr >= 16'd64 && cfg_addr < 16'd96)
      bank_hi[cfg_addr[4:0]] <= cfg_data;
  end
  wire [31:0] word_in = !ev_ch[6] ? bank_lo[ev_ch[5:0]] :
                        !ev_ch[5] ? bank_hi[ev_ch[4:0]] : 32'b0;
  wire signed [7:0] fx = word_in[7:0];
  wire signed [7:0] fy = word_in[15:8];
  wire signed [7:0] sx = word_in[23:16];
  wire signed [7:0] sy = word_in[31:24];
  reg signed [14:0] ax, ay, bx, by;
  reg signed [31:0] fast_x, fast_y, slow_x, slow_y, delay_x, delay_y;
  always @(posedge clk) begin
    if (reset) begin
      ax <= 0; ay <= 0; bx <= 0; by <= 0;
      fast_x <= 0; fast_y <= 0; slow_x <= 0; slow_y <= 0;
      delay_x <= 0; delay_y <= 0; out_valid <= 0;
    end else begin
      out_valid <= tick;
      if (tick) begin
        fast_x <= fast_x - (fast_x >>> KF) + ax;
        fast_y <= fast_y - (fast_y >>> KF) + ay;
        slow_x <= slow_x - (slow_x >>> KS) + bx;
        slow_y <= slow_y - (slow_y >>> KS) + by;
        // Nonblocking assignments deliberately use the previous slow state.
        delay_x <= delay_x - (delay_x >>> KS) + slow_x;
        delay_y <= delay_y - (delay_y >>> KS) + slow_y;
        ax <= 0; ay <= 0; bx <= 0; by <= 0;
      end else if (ev_valid) begin
        ax <= ax + fx; ay <= ay + fy;
        bx <= bx + sx; by <= by + sy;
      end
    end
  end
  assign cfg_ready = 1'b1;
  assign ev_ready = 1'b1;
  assign clk_req = tick | out_valid;
  assign out_x = fast_x + (delay_x >>> KS);
  assign out_y = fast_y + (delay_y >>> KS);
endmodule
