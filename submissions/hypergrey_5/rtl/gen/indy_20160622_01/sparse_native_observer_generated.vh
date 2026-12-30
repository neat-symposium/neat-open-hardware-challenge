module native_pulse_lane(
    input wire clk, reset, observe,
    input wire signed [7:0] x,
    output reg signed [8:0] fast_seen, slow_seen
);
    reg signed [7:0] previous;
    reg signed [8:0] fast_store, slow_store;
    reg [5:0] age;
    function automatic signed [8:0] atten(input signed [8:0] s, input [2:0] q);
        reg signed [9:0] widened;
        begin
            widened = s;
            atten = s < 0 ? -((-widened) >>> q) : widened >>> q;
        end
    endfunction
    function automatic signed [8:0] clip9(input signed [10:0] s);
        if (s > 11'sd255) clip9 = 9'sd255;
        else if (s < -11'sd255) clip9 = -9'sd255;
        else clip9 = s[8:0];
    endfunction
    wire signed [8:0] change = $signed({x[7],x}) - $signed({previous[7],previous});
    wire [2:0] fast_shift = {2'b0,age>=2} + {2'b0,age>=6} + {2'b0,age>=14} + {2'b0,age>=28};
    wire [2:0] slow_shift = {2'b0,age>=6} + {2'b0,age>=16} + {2'b0,age>=32} + {2'b0,age>=48};
    wire signed [8:0] prior_fast = age>=48 ? 9'sd0 : atten(fast_store,fast_shift);
    wire signed [8:0] prior_slow = age>=63 ? 9'sd0 : atten(slow_store,slow_shift);
    wire signed [10:0] step = {{2{change[8]}},change};
    wire signed [8:0] new_fast = clip9(atten(prior_fast,3'd1) + (step <<< 1));
    wire signed [10:0] slow_wide = {{2{prior_slow[8]}},prior_slow};
    wire signed [8:0] new_slow = clip9(slow_wide - atten(prior_slow,3'd2) + step);
    // A repeated input leaves the stored seed unchanged. The visible
    // states and age still update on every observed bin.
    wire store_clock;
    wire changed = x != previous;
    `NEAT_ICG(u_store_clock, clk, reset | (observe & changed), store_clock)
    always @(posedge store_clock) begin
        previous <= reset ? 8'sd0 : x;
        fast_store <= reset ? 9'sd0 : new_fast;
        slow_store <= reset ? 9'sd0 : new_slow;
    end
    always @(posedge clk) begin
        if (reset) begin
            fast_seen <= 0; slow_seen <= 0;
            age <= 0;
        end else if (observe) begin
            if (changed) begin
                fast_seen <= new_fast; slow_seen <= new_slow;
                age <= 0;
            end else begin
                fast_seen <= prior_fast; slow_seen <= prior_slow;
                if (age != 63) age <= age + 1'b1;
            end
        end
    end
endmodule

module sparse_native_observer(
    input wire clk, reset, observe, config_clk,
    input wire [15:0] config_address,
    input wire [31:0] config_data,
    input wire [99:0] dots,
    input wire motion_x_nonnegative,
    output wire signed [16:0] calc_x, calc_y
);
    function automatic signed [7:0] clip8(input signed [25:0] s);
        if (s > 26'sd127) clip8 = 8'sd127;
        else if (s < -26'sd127) clip8 = -8'sd127;
        else clip8 = s[7:0];
    endfunction
    function automatic signed [8:0] weight(input signed [7:0] v, input [1:0] w);
        reg signed [8:0] x;
        begin
            x = {v[7],v};
            weight = w == 2'b01 ? x : (w == 2'b11 ? -x : 9'sd0);
        end
    endfunction
    wire signed [25:0] input_0 = $signed(dots[0 +: 25]);
wire signed [25:0] normalized_0 = (input_0 - (26'sd0)) >>> 5;
wire signed [7:0] x0 = clip8(normalized_0);
wire signed [25:0] input_1 = $signed(dots[25 +: 25]);
wire signed [25:0] normalized_1 = (input_1 - (26'sd0)) >>> 6;
wire signed [7:0] x1 = clip8(normalized_1);
wire signed [25:0] input_4 = $signed(dots[50 +: 25]);
wire signed [25:0] normalized_4 = (input_4 - (-26'sd976)) >>> 8;
wire signed [7:0] x4 = clip8(normalized_4);
wire signed [25:0] input_5 = $signed(dots[75 +: 25]);
wire signed [25:0] normalized_5 = (input_5 - (26'sd640)) >>> 8;
wire signed [7:0] x5 = clip8(normalized_5);
    wire signed [8:0] fast_seen0, slow_seen0;
    native_pulse_lane u0 (.clk(clk), .reset(reset), .observe(observe), .x(x0),
                          .fast_seen(fast_seen0), .slow_seen(slow_seen0));
    wire signed [8:0] fast_seen4, slow_seen4;
    native_pulse_lane u1 (.clk(clk), .reset(reset), .observe(observe), .x(x4),
                          .fast_seen(fast_seen4), .slow_seen(slow_seen4));
    wire signed [8:0] fast_seen5, slow_seen5;
    native_pulse_lane u2 (.clk(clk), .reset(reset), .observe(observe), .x(x5),
                          .fast_seen(fast_seen5), .slow_seen(slow_seen5));
    reg signed [7:0] level_y;
    always @(posedge clk)
        if (reset) level_y <= 0;
        else if (observe) level_y <= x1;
    wire signed [25:0] raw_0 = $signed(slow_seen4);
wire signed [7:0] n0 = clip8((raw_0 - (26'sd0)) <<< 2);
wire signed [25:0] raw_1 = $signed(slow_seen5);
wire signed [7:0] n1 = clip8((raw_1 - (26'sd0)) <<< 1);
wire signed [25:0] raw_2 = $signed(((fast_seen0 >= 0) == motion_x_nonnegative ? slow_seen0 : 9'sd0));
wire signed [7:0] n2 = clip8((raw_2 - (26'sd0)) <<< 1);
wire signed [25:0] raw_3 = $signed(level_y);
wire signed [7:0] n3 = clip8((raw_3 - (26'sd0)) <<< 0);
    reg [7:0] weight_bits;
    reg signed [15:0] bias_x, bias_y;
    always @(posedge config_clk) begin
        if (config_address[1:0] == 2'd0) weight_bits <= config_data[7:0];
        if (config_address[1:0] == 2'd1) bias_x <= config_data[15:0];
        if (config_address[1:0] == 2'd2) bias_y <= config_data[15:0];
    end
    assign calc_x = $signed(bias_x) + weight(n0,weight_bits[1:0]);
    assign calc_y = $signed(bias_y) + weight(n1,weight_bits[3:2]) +
                   weight(n2,weight_bits[5:4]) + weight(n3,weight_bits[7:6]);
endmodule
