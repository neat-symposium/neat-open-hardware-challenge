`include "hyper_grey_electrodes.vh"
`timescale 1ns/1ps

module neat_decoder (
    input wire clk, reset, cfg_valid,
    output wire cfg_ready,
    input wire [15:0] cfg_addr,
    input wire [31:0] cfg_data,
    input wire ev_valid,
    output wire ev_ready,
    input wire [6:0] ev_ch,
    input wire tick,
    output wire out_valid,
    output wire [31:0] out_x, out_y,
    output wire clk_req
);
    wire base_ready, base_valid, base_request, busy, feature_read;
    wire signed [31:0] base_x, base_y, forest_x, forest_y;
    wire [99:0] observer_dots;
    wire [1:0] forest_route;
    wire [335:0] state_a;
    wire [559:0] state_b, state_e5;
    wire [479:0] state_c;
    wire [10:0] tap;
    wire signed [15:0] tap_value;
    wire forest_done, biphasic_busy, biphasic_valid;
    reg wait_for_biphasic, correction_ready;
    wire correction_done = correction_ready | biphasic_valid;
    wire event_accepted = ev_valid && ev_ready;
    wire accept = !busy && !base_valid && !biphasic_busy && !wait_for_biphasic && !tick;
    wire head_clock, context_clock, clock_center_x, clock_center_y, clock_config;
    wire config_bank = cfg_valid && cfg_addr[15:4] == 12'h1c0;
    reg signed [31:0] center_x, center_y;
    reg [31:0] config_word;

    assign ev_ready = accept && base_ready;
    assign clk_req = base_request | base_valid | busy | forest_done | out_valid | ev_valid | biphasic_busy | wait_for_biphasic;

    `NEAT_ICG(u_center_x, clk, config_bank & (cfg_addr[3:0] == 0), clock_center_x)
    `NEAT_ICG(u_center_y, clk, config_bank & (cfg_addr[3:0] == 1), clock_center_y)
    `NEAT_ICG(u_config, clk, config_bank & (cfg_addr[3:0] == 2), clock_config)
    `NEAT_ICG(u_forest_clock, clk, reset | base_valid | busy | forest_done, head_clock)
    `NEAT_ICG(u_context_clock, clk, reset | base_valid, context_clock)
    always @(posedge clock_center_x) center_x <= cfg_data;
    always @(posedge clock_center_y) center_y <= cfg_data;
    always @(posedge clock_config) config_word <= cfg_data;

    wire core_clock;
    // Preserve every requested native core edge while the forest runs independently.
    `NEAT_ICG(u_core_clock, clk, reset | cfg_valid | ev_valid | tick | base_valid | base_request, core_clock)
    neat_e5_core core (
        .clk(core_clock), .reset(reset), .cfg_valid(cfg_valid), .cfg_ready(cfg_ready), .cfg_addr(cfg_addr),
        .cfg_data(cfg_data), .ev_valid(ev_valid & accept), .ev_ready(base_ready), .ev_ch(ev_ch),
        .tick(tick), .out_valid(base_valid), .out_x(base_x), .out_y(base_y), .clk_req(base_request),
        .forest_a(state_a), .forest_b(state_b), .forest_c(state_c), .forest_e5(state_e5),
        .observer_dots(observer_dots)
    );

    // The three frozen E5 calibrations normalize by 2^11 or 2^12, then clip to [-63,63].
    function automatic signed [6:0] velocity_code(input signed [31:0] raw, input signed [31:0] center,
                                                    input slow_shift);
        reg signed [32:0] delta;
        reg signed [32:0] scaled;
        begin
            delta = $signed({raw[31],raw}) - $signed({center[31],center});
            scaled = slow_shift ? delta >>> 12 : delta >>> 11;
            velocity_code = scaled > 33'sd63 ? 7'sd63 : scaled < -33'sd63 ? -7'sd63 : scaled[6:0];
        end
    endfunction
    function automatic [7:0] magnitude(input signed [7:0] value);
        magnitude = value < 0 ? -value : value;
    endfunction

    reg signed [6:0] history_x [0:23];
    reg signed [6:0] history_y [0:23];
    reg [23:0] cursor;
    reg [4:0] live_count;
    reg signed [6:0] initial_x, initial_y;
    wire [6:0] short_hist_x [0:23], short_hist_y [0:23];
    wire [6:0] long_hist_x [0:23], long_hist_y [0:23];
    wire signed [6:0] hist8_x = live_count < 8 ? initial_x : short_hist_x[23];
    wire signed [6:0] hist8_y = live_count < 8 ? initial_y : short_hist_y[23];
    wire signed [6:0] hist24_x = live_count < 24 ? initial_x : long_hist_x[23];
    wire signed [6:0] hist24_y = live_count < 24 ? initial_y : long_hist_y[23];
    wire signed [6:0] cur_x = velocity_code(base_x, center_x, config_word[24]);
    wire signed [6:0] cur_y = velocity_code(base_y, center_y, config_word[25]);
    for (genvar g = 0; g < 24; g = g + 1) begin : g_history
        wire group_clk;
        `NEAT_ICG(u_slot, context_clock, cursor[g] && !reset, group_clk)
        always @(posedge group_clk) begin
            history_x[g] <= cur_x;
            history_y[g] <= cur_y;
        end
        wire [6:0] sx_prev, sy_prev, lx_prev, ly_prev;
        if (g == 0) begin
            assign {sx_prev, sy_prev, lx_prev, ly_prev} = 28'd0;
        end else begin
            assign sx_prev = short_hist_x[g-1];
            assign sy_prev = short_hist_y[g-1];
            assign lx_prev = long_hist_x[g-1];
            assign ly_prev = long_hist_y[g-1];
        end
        assign short_hist_x[g] = sx_prev | (history_x[g] & {7{cursor[(g+8)%24]}});
        assign short_hist_y[g] = sy_prev | (history_y[g] & {7{cursor[(g+8)%24]}});
        assign long_hist_x[g] = lx_prev | (history_x[g] & {7{cursor[g]}});
        assign long_hist_y[g] = ly_prev | (history_y[g] & {7{cursor[g]}});
    end
    reg first_velocity;
    reg [127:0] captured_context;
    wire signed [7:0] sx = {cur_x[6], cur_x};
    wire signed [7:0] sy = {cur_y[6], cur_y};
    wire signed [7:0] short_x = first_velocity ? 8'sd0 : sx - $signed({hist8_x[6], hist8_x});
    wire signed [7:0] short_y = first_velocity ? 8'sd0 : sy - $signed({hist8_y[6], hist8_y});
    wire signed [7:0] long_x = first_velocity ? 8'sd0 : sx - $signed({hist24_x[6], hist24_x});
    wire signed [7:0] long_y = first_velocity ? 8'sd0 : sy - $signed({hist24_y[6], hist24_y});
    wire [7:0] speed = magnitude(sx) >= magnitude(sy) ? magnitude(sx) : magnitude(sy);
    wire [7:0] change = magnitude(short_x) >= magnitude(short_y) ? magnitude(short_x) : magnitude(short_y);
    wire [8:0] context_score = {1'b0, speed} + {change, 1'b0};
    always @(posedge context_clock) begin
        if (reset) begin
            first_velocity <= 1'b1;
            cursor <= 24'd1;
            live_count <= 5'd0;
            captured_context <= 128'd0;
        end else begin
            first_velocity <= 1'b0;
            if (first_velocity) begin
                initial_x <= cur_x;
                initial_y <= cur_y;
            end
            if (live_count < 24) live_count <= live_count + 5'd1;
            cursor <= {cursor[22:0], cursor[23]};
            captured_context <= {8'd0, change, 8'd0, speed,
                {{8{long_y[7]}},long_y}, {{8{long_x[7]}},long_x},
                {{8{short_y[7]}},short_y}, {{8{short_x[7]}},short_x},
                {{8{sy[7]}},sy}, {{8{sx[7]}},sx}};
        end
    end

    forest_features features (
        .clk(clk), .reset(reset), .tick(tick), .take_event(event_accepted), .ev_ch(ev_ch),
        .state_a(state_a), .state_b(state_b), .state_c(state_c), .state_e5(state_e5),
        .context_values(captured_context), .feature_index(tap), .feature_value(tap_value)
    );
    forest_head head (
        .clk(head_clock), .reset(reset), .start(base_valid), .context_score(context_score),
        .base_x(base_x), .base_y(base_y), .gains_x(config_word[11:0]), .gains_y(config_word[23:12]),
        .shift_x({4'd0,config_word[26]}), .shift_y({4'd0,config_word[27]}), .tree_limit(6'd32),
        .feature_value(tap_value), .feature_index(tap), .feature_read(feature_read), .busy(busy),
        .done(forest_done), .corrected_x(forest_x), .corrected_y(forest_y), .route_now(forest_route)
    );

    wire observer_cfg = cfg_valid && cfg_addr[15:2] == (16'h1d00 >> 2);
    wire observer_clock;
    `NEAT_ICG(u_observer_clock, clk, reset | base_valid | observer_cfg, observer_clock)
    wire observer_cfg_clock;
    `NEAT_ICG(u_observer_cfg, observer_clock, observer_cfg, observer_cfg_clock)
    reg [29:0] observer_gains;
    reg [1:0] observer_regime;
    always @(posedge observer_cfg_clock)
        if (cfg_addr[1:0] == 2'd3) observer_gains <= cfg_data[29:0];
    always @(posedge observer_clock) begin
        if (reset) observer_regime <= 2'd0;
        else if (base_valid) observer_regime <= forest_route;
    end
    wire [4:0] observer_gain_x = observer_gains[10*observer_regime +: 5];
    wire [4:0] observer_gain_y = observer_gains[10*observer_regime+5 +: 5];
    wire signed [16:0] observer_x, observer_y;
    sparse_native_observer observer (
        .clk(observer_clock), .reset(reset), .observe(base_valid),
        .config_clk(observer_cfg_clock), .config_address(cfg_addr), .config_data(cfg_data),
        .dots(observer_dots), .motion_x_nonnegative(~forest_x[31]), .calc_x(observer_x), .calc_y(observer_y)
    );

    function automatic signed [31:0] observer_offset(input signed [16:0] value,
                                                         input [4:0] gain, input shift);
        reg signed [20:0] extended, scaled, mixed_value, mixed_term, mixed_sum;
        reg signed [21:0] shifted;
        begin
            extended = {{4{value[16]}}, value};
            // All composite gains are 3v or 5v followed by a left shift.
            // Leave the shared adder quiet for every other gain code.
            mixed_value = (gain == 5'd6 || gain == 5'd10 || gain == 5'd12) ? extended : 21'sd0;
            mixed_term = gain == 5'd10 ? mixed_value <<< 2 : mixed_value <<< 1;
            mixed_sum = mixed_value + mixed_term;
            case (gain)
                5'd1: scaled = extended;
                5'd2: scaled = extended <<< 1;
                5'd4: scaled = extended <<< 2;
                5'd6: scaled = mixed_sum <<< 1;
                5'd8: scaled = extended <<< 3;
                5'd10: scaled = mixed_sum <<< 1;
                5'd12: scaled = mixed_sum <<< 2;
                5'd16: scaled = extended <<< 4;
                default: scaled = 21'sd0;
            endcase
            shifted = shift ? $signed({scaled, 1'b0}) : $signed({scaled[20], scaled});
            observer_offset = {{10{shifted[21]}}, shifted};
        end
    endfunction
    wire signed [31:0] delta_x, delta_y;
    assign out_x = forest_x + observer_offset(observer_x, observer_gain_x, config_word[26]) + delta_x;
    assign out_y = forest_y + observer_offset(observer_y, observer_gain_y, config_word[27]) + delta_y;

    wire [11:0] selected_hit;
    reg [11:0] hits;
    wire hit_clock, biphasic_clock, join_clock;
    wire lag_config = cfg_valid && cfg_addr[15:5] == (16'h1e00 >> 5);
    assign selected_hit[0] = event_accepted && ev_ch == `HG_EVENT_CH_0;
    assign selected_hit[1] = event_accepted && ev_ch == `HG_EVENT_CH_1;
    assign selected_hit[2] = event_accepted && ev_ch == `HG_EVENT_CH_2;
    assign selected_hit[3] = event_accepted && ev_ch == `HG_EVENT_CH_3;
    assign selected_hit[4] = event_accepted && ev_ch == `HG_EVENT_CH_4;
    assign selected_hit[5] = event_accepted && ev_ch == `HG_EVENT_CH_5;
    assign selected_hit[6] = event_accepted && ev_ch == `HG_EVENT_CH_6;
    assign selected_hit[7] = event_accepted && ev_ch == `HG_EVENT_CH_7;
    assign selected_hit[8] = event_accepted && ev_ch == `HG_EVENT_CH_8;
    assign selected_hit[9] = event_accepted && ev_ch == `HG_EVENT_CH_9;
    assign selected_hit[10] = event_accepted && ev_ch == `HG_EVENT_CH_10;
    assign selected_hit[11] = event_accepted && ev_ch == `HG_EVENT_CH_11;
    `NEAT_ICG(u_biphasic_hits, clk, reset | tick | (|(selected_hit & ~hits)), hit_clock)
    always @(posedge hit_clock)
        if (reset || tick) hits <= 12'd0;
        else hits <= hits | selected_hit;

    `NEAT_ICG(u_biphasic_run, clk, reset | tick | lag_config | biphasic_busy, biphasic_clock)
    event_biphasic u_biphasic (
        .clk(biphasic_clock), .reset(reset), .observe(tick), .hits(hits),
        .cfg_valid(lag_config), .cfg_index(cfg_addr[4:0]), .cfg_data(cfg_data),
        .busy(biphasic_busy), .valid(biphasic_valid), .delta_x(delta_x), .delta_y(delta_y)
    );

    // Most bins finish the event correction during the native decoder.
    // Hold the forest output across the remaining MAC edges when needed.
    wire latch_biphasic_valid = biphasic_valid && !correction_ready;
    `NEAT_ICG(u_biphasic_join, clk, reset | tick | forest_done | latch_biphasic_valid |
              (wait_for_biphasic && correction_done), join_clock)
    always @(posedge join_clock) begin
        if (reset || tick) begin
            wait_for_biphasic <= 1'b0;
            correction_ready <= 1'b0;
        end else begin
            if (biphasic_valid) correction_ready <= 1'b1;
            if (forest_done) wait_for_biphasic <= !correction_done;
            else if (correction_done) wait_for_biphasic <= 1'b0;
        end
    end
    assign out_valid = (forest_done || wait_for_biphasic) && correction_done;
endmodule
