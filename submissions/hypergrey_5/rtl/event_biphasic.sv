
`ifdef NEAT_SYNTH
  `define BIP_ICG(name, cl, en, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(cl),.GATE(en),.GCLK(g))
`else
  `define BIP_ICG(name, cl, en, g) biphasic_clkgate name (.clk(cl),.enable(en),.gclk(g))
module biphasic_clkgate(input wire clk,enable,output wire gclk);
  reg enable_q;
  always @* if (!clk) enable_q=enable;
  assign gclk=clk&enable_q;
endmodule
`endif

module biphasic_ring #(
  parameter integer W=12,
  parameter integer N=8
)(input wire clk,reset,observe,
  input wire [N-1:0] hits,
  output wire [3*N-1:0] step, output wire[N-1:0] changed);
  localparam integer DEPTH=2*W;
  wire update_clk;
  `BIP_ICG(u_update,clk,reset|observe,update_clk);
  reg [DEPTH-1:0] cursor;
  wire [N-1:0] history[0:DEPTH-1];
  always @(posedge update_clk)
    cursor <= reset ? {{(DEPTH-1){1'b0}},1'b1} : {cursor[DEPTH-2:0],cursor[DEPTH-1]};
  genvar k,j;
  generate
   for(k=0;k<DEPTH;k=k+1) begin : g_row
    wire row_clk;
    wire changed = |(history[k]^hits);
    `BIP_ICG(u_write,update_clk,reset|(cursor[k]&changed),row_clk);
    reg [N-1:0] old_row;
    always @(posedge row_clk) old_row <= reset ? {N{1'b0}} : hits;
    assign history[k]=old_row;
   end
   for(j=0;j<N;j=j+1) begin : g_chan
    wire [DEPTH-1:0] middle,expired;
    for(genvar pos=0;pos<DEPTH;pos=pos+1) begin : g_select
      assign expired[pos]=history[pos][j]&cursor[pos];
      assign middle[pos]=history[pos][j]&cursor[(pos+DEPTH-W)%DEPTH];
    end
    wire m=|middle;
    wire e=|expired;

    wire signed [2:0] increment=$signed({2'd0,hits[j]})+$signed({2'd0,e})-
                                          $signed({1'd0,m,1'b0});
    reg signed [2:0] recorded;
    always @(posedge update_clk) recorded <= reset ? 3'sd0 : increment;
    assign changed[j]=|increment;
    assign step[3*j+:3]=recorded;
   end
  endgenerate
endmodule

module biphasic_banked_ring #(
  parameter integer N=8,
  parameter integer ISOLATE_DATA=0
)(input wire clk,reset,observe,
  input wire [N-1:0] hits,
  output wire [3*N-1:0] step, output wire[N-1:0] changed);
  localparam integer ROWS=4, BANKS=6;
  wire update_clk;
  `BIP_ICG(u_update,clk,reset|observe,update_clk);
  reg [ROWS-1:0] row;
  reg [BANKS-1:0] bank;
  wire [N-1:0] expired, middle;
  wire [N-1:0] bank_read[0:BANKS-1];
  // Only the expired row can be rewritten. Its read also serves the
  // sliding update, so the write check needs just one comparison.
  wire write_needed = |(expired ^ hits);
  always @(posedge update_clk) begin
    if (reset) begin
      row <= 4'b0001;
      bank <= 6'b000001;
    end else begin
      row <= {row[ROWS-2:0],row[ROWS-1]};
      if (row[ROWS-1]) bank <= {bank[BANKS-2:0],bank[BANKS-1]};
    end
  end
  for (genvar b=0;b<BANKS;b=b+1) begin : g_bank
    wire bank_clk;
    wire [N-1:0] history[0:ROWS-1];
    wire [N-1:0] data_in=reset || (ISOLATE_DATA && !bank[b]) ? {N{1'b0}} : hits;
    `BIP_ICG(u_bank,update_clk,reset|(bank[b]&write_needed),bank_clk);
    for (genvar r=0;r<ROWS;r=r+1) begin : g_row
      wire row_clk;
      reg [N-1:0] word;
      `BIP_ICG(u_write,bank_clk,reset|row[r],row_clk);
      always @(posedge row_clk) word<=data_in;
      assign history[r]=word;
    end
    for (genvar c=0;c<N;c=c+1) begin : g_read
      wire [ROWS-1:0] select_bits;
      for (genvar r=0;r<ROWS;r=r+1) begin : g_select
        assign select_bits[r]=history[r][c]&row[r];
      end
      assign bank_read[b][c]=|select_bits;
    end
  end
  for (genvar c=0;c<N;c=c+1) begin : g_chan
    wire [BANKS-1:0] delayed_bits, expired_bits;
    for (genvar b=0;b<BANKS;b=b+1) begin : g_select
      assign expired_bits[b] = bank_read[b][c]&bank[b];
      // The middle tap is 12 rows ahead of expired: three banks, same row.
      assign delayed_bits[b] = bank_read[b][c]&bank[(b+BANKS/2)%BANKS];
    end
    assign expired[c]=|expired_bits;
    assign middle[c]=|delayed_bits;
    wire paired_hit = hits[c] & expired[c];
    wire [2:0] increment = {middle[c] & !paired_hit,
                             middle[c] ^ paired_hit,
                             hits[c] ^ expired[c]};
    reg [2:0] recorded;
    always @(posedge update_clk) recorded <= reset ? 3'd0 : increment;
    assign changed[c]=|increment;
    assign step[3*c+:3]=recorded;
  end
endmodule

module event_biphasic (
  input wire clk,reset,observe,
  input wire [11:0] hits,
  input wire cfg_valid,
  input wire [4:0] cfg_index,
  input wire [31:0] cfg_data,
  output reg busy,valid,
  output reg signed [31:0] delta_x,delta_y
);
  `include "event_biphasic_lanes.vh"
  wire [11:0] coeff[0:11];
  reg [5:0] scale;
  reg signed [15:0] x_bias,y_bias;
  wire cfg_clk,scale_clk,x_bias_clk,y_bias_clk;
  `BIP_ICG(u_cfg,clk,cfg_valid,cfg_clk);
  `BIP_ICG(u_scale,cfg_clk,(cfg_index==12),scale_clk);
  `BIP_ICG(u_x_bias,cfg_clk,(cfg_index==13),x_bias_clk);
  `BIP_ICG(u_y_bias,cfg_clk,(cfg_index==14),y_bias_clk);
  always @(posedge scale_clk) scale<=cfg_data[5:0];
  always @(posedge x_bias_clk) x_bias<=cfg_data[15:0];
  always @(posedge y_bias_clk) y_bias<=cfg_data[15:0];
  for(genvar i=0;i<12;i=i+1) begin : g_cfg
    localparam integer COEFF_ID=i;
    reg [11:0] data;
    wire write_clk;
    `BIP_ICG(u_coeff,cfg_clk,(cfg_index==COEFF_ID),write_clk);
    always @(posedge write_clk) data<=cfg_data[11:0];
    assign coeff[COEFF_ID]=data;
  end


  wire seq_clk;
  `BIP_ICG(u_seq,clk,reset|observe|busy,seq_clk);
  reg [11:0] pending;
  wire [11:0] grant=pending&(~pending+12'd1);
  wire [11:0] remaining=pending&~grant;
  wire [2:0] step;
  wire [11:0] w;
  for(genvar bit_id=0;bit_id<3;bit_id=bit_id+1) begin : g_change
    wire [11:0] pick;
    for(genvar i=0;i<12;i=i+1) begin : g_pick
      assign pick[i]=grant[i]&motion_step[3*i+bit_id];
    end
    assign step[bit_id]=|pick;
  end
  for(genvar bit_id=0;bit_id<12;bit_id=bit_id+1) begin : g_weight
    wire [11:0] pick;
    for(genvar i=0;i<12;i=i+1) begin : g_pick
      assign pick[i]=grant[i]&coeff[i][bit_id];
    end
    assign w[bit_id]=|pick;
  end
  reg signed [15:0] sum_x,sum_y;
  wire twice=(step==3'b010)||(step==3'b110);
  // A doubled signed six-bit coefficient can be -64. Negating it
  // can produce +64, so form the signed step in eight bits.
  wire signed [7:0] w_x={{2{w[5]}},w[5:0]};
  wire signed [7:0] w_y={{2{w[11]}},w[11:6]};
  wire signed [7:0] big_x=twice ? w_x<<<1 : w_x;
  wire signed [7:0] big_y=twice ? w_y<<<1 : w_y;
  wire signed [7:0] signed_x=step[2] ? -big_x : big_x;
  wire signed [7:0] signed_y=step[2] ? -big_y : big_y;
  wire signed [15:0] next_x=sum_x+signed_x;
  wire signed [15:0] next_y=sum_y+signed_y;
  wire signed [15:0] final_x=observe ? sum_x : next_x;
  wire signed [15:0] final_y=observe ? sum_y : next_y;
  wire signed [31:0] wide_x={{16{final_x[15]}},final_x};
  wire signed [31:0] wide_y={{16{final_y[15]}},final_y};
  wire signed [31:0] offset_x={{16{x_bias[15]}},x_bias};
  wire signed [31:0] offset_y={{16{y_bias[15]}},y_bias};
  wire signed [31:0] weighted_x=(wide_x<<<scale[2:0])+offset_x;
  wire signed [31:0] weighted_y=(wide_y<<<scale[5:3])+offset_y;
  wire complete=(observe && !(|changed)) || (!observe && busy && !(|remaining));
  always @(posedge seq_clk) begin
    if (reset) begin
      pending<=0; sum_x<=0; sum_y<=0; busy<=0; valid<=0;
    end else begin
      if (observe) begin
        pending<=changed;
        busy<=|changed;
        valid<=!(|changed);
      end else if (busy) begin
        pending<=remaining;
        sum_x<=next_x; sum_y<=next_y;
        busy<=|remaining;
        valid<=!(|remaining);
      end
    end
  end
  // The correction registers need only the commit edge. This gate is
  // a sibling of the sequencer gate on the same branch clock.
  wire delta_clk;
  `BIP_ICG(u_delta,clk,reset|complete,delta_clk);
  always @(posedge delta_clk) begin
    delta_x<=reset ? 32'sd0 : weighted_x>>>1;
    delta_y<=reset ? 32'sd0 : weighted_y>>>1;
  end

endmodule
`undef BIP_ICG
