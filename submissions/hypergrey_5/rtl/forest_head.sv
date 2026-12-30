`ifndef FOREST_ICG
`ifdef NEAT_SYNTH
  `define FOREST_ICG(name, c, e, g) sky130_fd_sc_hd__dlclkp_1 name (.CLK(c), .GATE(e), .GCLK(g));
`else
  `define FOREST_ICG(name, c, e, g) neat_clkgate name (.clk(c), .en(e), .gclk(g));
`endif
`endif

// Consecutive trees reuse their root comparison when the predicate is identical.
// Terminal splits carry both leaf contributions in the same ROM word group.
// Widths are bound to the frozen forest and its integrated feature/config range.
module forest_head (
    input logic clk,
    input logic reset,
    input logic start,
    input logic [8:0] context_score,
    input logic signed [31:0] base_x, base_y,
    input logic [11:0] gains_x, gains_y,
    input logic signed [4:0] shift_x, shift_y,
    input logic [5:0] tree_limit,
    input logic signed [15:0] feature_value,
    output logic [10:0] feature_index,
    output logic feature_read,
    output logic busy,
    output logic done,
    output logic signed [31:0] corrected_x, corrected_y,
    output wire [1:0] route_now
);
    logic [1:0] expert, route;
    logic [5:0] tree, saved_limit;
    logic [3:0] node, gain_x, gain_y, saved_gain_x, saved_gain_y;
    logic [10:0] tap;
    logic signed [31:0] saved_x, saved_y;
    logic saved_shift_x, saved_shift_y;
    logic signed [10:0] cut, observed;
    logic signed [7:0] left_x, left_y, right_x, right_y, leaf_x, leaf_y;
    logic signed [11:0] accumulator_x, accumulator_y, next_x, next_y;
    logic is_leaf, terminal, take_right, tree_end;
    logic root_right;
    wire reuse_next_root;
    wire capture_clock, finish_clock, accumulate_clock_x, accumulate_clock_y;

    assign route_now = route;
    `include "forest_parameters.svh"

    always_comb begin
        route = context_score >= CUT1 ? 2'd2 : (context_score >= CUT0 ? 2'd1 : 2'd0);
        case (route)
            2'd0: begin gain_x = gains_x[3:0]; gain_y = gains_y[3:0]; end
            2'd1: begin gain_x = gains_x[7:4]; gain_y = gains_y[7:4]; end
            default: begin gain_x = gains_x[11:8]; gain_y = gains_y[11:8]; end
        endcase
    end

    forest_rom rom (
        .address({expert, tree, node}), .is_leaf(is_leaf), .terminal(terminal),
        .reuse_next_root(reuse_next_root),
        .index(tap), .cut(cut), .left_x(left_x), .left_y(left_y),
        .right_x(right_x), .right_y(right_y)
    );
    assign feature_read = busy && !is_leaf;
    assign feature_index = feature_read ? tap : 11'h7ff;
    assign observed = feature_read ? feature_value[10:0] : 11'sd0;
    assign take_right = observed > cut;
    assign tree_end = is_leaf || terminal;
    // Predicate words are not leaf contributions. Keep their bits out of the adders.
    wire leaf_right = terminal && take_right;
    assign leaf_x = busy && tree_end && saved_gain_x != 0 ?
                    (leaf_right ? right_x : left_x) : 8'sd0;
    assign leaf_y = busy && tree_end && saved_gain_y != 0 ?
                    (leaf_right ? right_y : left_y) : 8'sd0;
    assign next_x = accumulator_x + $signed({{4{leaf_x[7]}}, leaf_x});
    assign next_y = accumulator_y + $signed({{4{leaf_y[7]}}, leaf_y});

    wire accept_start = start && !busy;
    wire bypass = accept_start && gain_x == 0 && gain_y == 0;
    wire run_start = accept_start && !bypass;
    wire final_tree = busy && tree == saved_limit;
    wire store_output = final_tree && tree_end;
    // The output scale and addition only matter during the final tree.
    wire signed [11:0] finish_x = final_tree ? next_x : 12'sd0;
    wire signed [11:0] finish_y = final_tree ? next_y : 12'sd0;
    wire advance_tree = busy && tree_end && tree != saved_limit;

    `FOREST_ICG(u_capture, clk, reset | run_start, capture_clock)
    `FOREST_ICG(u_finish, clk, reset | bypass | store_output, finish_clock)
    `FOREST_ICG(u_sum_x, clk, reset | (run_start && gain_x != 0) | (advance_tree && saved_gain_x != 0), accumulate_clock_x)
    `FOREST_ICG(u_sum_y, clk, reset | (run_start && gain_y != 0) | (advance_tree && saved_gain_y != 0), accumulate_clock_y)

    function automatic signed [31:0] correct(
        input signed [11:0] value,
        input [3:0] gain,
        input shift
    );
        logic signed [15:0] extended, scaled;
        logic signed [16:0] shifted;
        extended = {{4{value[11]}}, value};
        case (gain)
            4'd1: scaled = extended;
            4'd2: scaled = extended <<< 1;
            4'd4: scaled = extended <<< 2;
            4'd6: scaled = (extended <<< 2) + (extended <<< 1);
            4'd8: scaled = extended <<< 3;
            default: scaled = 16'sd0;
        endcase
        shifted = shift ? $signed({scaled, 1'b0}) : $signed({scaled[15], scaled});
        correct = {{15{shifted[16]}}, shifted};
    endfunction

    always_ff @(posedge capture_clock) begin
        if (reset) begin
            saved_x <= 32'sd0;
            saved_y <= 32'sd0;
            saved_shift_x <= 1'b0;
            saved_shift_y <= 1'b0;
            saved_gain_x <= 4'd0;
            saved_gain_y <= 4'd0;
            saved_limit <= 6'd0;
        end else begin
            saved_x <= base_x;
            saved_y <= base_y;
            saved_shift_x <= shift_x[0];
            saved_shift_y <= shift_y[0];
            saved_gain_x <= gain_x;
            saved_gain_y <= gain_y;
            saved_limit <= tree_limit - 1'b1;
        end
    end

    always_ff @(posedge accumulate_clock_x) begin
        if (reset || run_start) accumulator_x <= 12'sd0;
        else accumulator_x <= next_x;
    end
    always_ff @(posedge accumulate_clock_y) begin
        if (reset || run_start) accumulator_y <= 12'sd0;
        else accumulator_y <= next_y;
    end

    always_ff @(posedge finish_clock) begin
        if (reset) begin
            corrected_x <= 32'sd0;
            corrected_y <= 32'sd0;
        end else if (bypass) begin
            corrected_x <= base_x;
            corrected_y <= base_y;
        end else begin
            corrected_x <= saved_x + correct(finish_x, saved_gain_x, saved_shift_x);
            corrected_y <= saved_y + correct(finish_y, saved_gain_y, saved_shift_y);
        end
    end

    always_ff @(posedge clk) begin
        if (reset) begin
            busy <= 1'b0;
            done <= 1'b0;
            expert <= 2'd0;
            tree <= 6'd0;
            node <= 4'd0;
            root_right <= 1'b0;
        end else begin
            done <= 1'b0;
            if (bypass) begin
                done <= 1'b1;
            end else if (run_start) begin
                expert <= route;
                tree <= 6'd0;
                node <= 4'd0;
                busy <= 1'b1;
            end else if (busy) begin
                if (node == 4'd0) root_right <= take_right;
                if (tree_end) begin
                    if (tree == saved_limit) begin
                        done <= 1'b1;
                        busy <= 1'b0;
                    end else begin
                        tree <= tree + 1'b1;
                        node <= reuse_next_root ? (root_right ? 4'd2 : 4'd1) : 4'd0;
                    end
                end else begin
                    node <= {node[2:0], 1'b0} + (take_right ? 4'd2 : 4'd1);
                end
            end
        end
    end
endmodule
