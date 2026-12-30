"""Regenerate the clock-gated physical forest feature block from trained predicates."""

from collections import defaultdict
import re

POLE_SHIFT = (0, 2, 4, 6, 8)


def feature_ids(forest):
    return sorted({int(i) for tree in forest for i in tree["features"][tree["columns"][tree["columns"] >= 0]]})


def requirements(features):
    poles = set()
    for feature in features:
        if feature < 480:
            poles.add(divmod(feature, 96))
        elif feature < 672:
            difference, electrode = divmod(feature - 480, 96)
            poles.update(((difference + 1, electrode), (difference + 3, electrode)))
        elif feature < 832:
            raise ValueError("The frozen forest unexpectedly needs SNN taps")
    return sorted(poles)


def native_tap(index):
    for offset, size, bits, name in ((0, 48, 7, "a"), (48, 112, 5, "b"),
                                     (160, 96, 5, "c"), (256, 112, 5, "e5")):
        if offset <= index < offset+size:
            return "{" + f"{16-bits}'d0, state_{name}[{(index-offset)*bits} +: {bits}]" + "}"
    raise ValueError(f"Unexpected native population index {index}")


def generate_features(features):
    poles = requirements(features)
    channels = sorted({c for _, c in poles})
    source = ["""module forest_features (
  input wire clk, reset, tick, take_event,
  input wire [6:0] ev_ch,
  input wire [335:0] state_a,
  input wire [559:0] state_b, state_e5,
  input wire [479:0] state_c,
  input wire [127:0] context_values,
  input wire [10:0] feature_index,
  output reg signed [15:0] feature_value
);
  wire event_clock, tick_clock;
  `NEAT_ICG(u_event, clk, reset | tick | take_event, event_clock)
  `NEAT_ICG(u_tick, clk, reset | tick, tick_clock)"""]
    for channel in channels:
        source.extend([f"  reg hit{channel};", f"  always @(posedge event_clock) begin",
                       f"    if (reset | tick) hit{channel} <= 1'b0;",
                       f"    else if (take_event && ev_ch == 7'd{channel}) hit{channel} <= 1'b1;", "  end"])
    for pole, channel in poles:
        if pole == 0:
            source.extend([f"  reg bin{channel};", f"  always @(posedge tick_clock) bin{channel} <= reset ? 1'b0 : hit{channel};",
                           f"  wire [15:0] f0_{channel} = {{7'd0,bin{channel},8'd0}};"])
            continue
        shift = POLE_SHIFT[pole]
        state_bits = 9 + shift
        name = f"state_{pole}_{channel}"
        source.extend([f"  reg [{state_bits-1}:0] {name};",
                       f"  always @(posedge tick_clock) begin",
                       f"    if (reset) {name} <= {state_bits}'d0;",
                       f"    else {name} <= {name} - ({name} >> {shift}) + {{{shift}'d0,hit{channel},8'd0}};",
                       "  end", f"  wire [15:0] f{pole}_{channel} = {{7'd0,{name}[{state_bits-1}:{shift}]}};"])
    source.extend(["  always @* begin", "    case (feature_index)"])
    for feature in features:
        if feature < 480:
            pole, channel = divmod(feature, 96)
            value = f"f{pole}_{channel}"
        elif feature < 672:
            diff, channel = divmod(feature - 480, 96)
            value = f"f{diff+1}_{channel} - f{diff+3}_{channel}"
        elif 832 <= feature < 1200:
            value = native_tap(feature - 832)
        elif 1200 <= feature < 1246:
            begin = (feature - 1200) * 8
            value = " + ".join(native_tap(k) for k in range(begin, begin+8))
        elif 1246 <= feature < 1254:
            value = f"context_values[{16*(feature-1246)} +: 16]"
        else:
            raise ValueError(f"Unimplemented feature {feature}")
        source.append(f"      11'd{feature}: feature_value = {value};")
    source.extend(["      default: feature_value = 16'sd0;", "    endcase", "  end", "endmodule", ""])
    return "\n".join(source)


def replace_one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one source occurrence of {old!r}")
    return text.replace(old, new, 1)


def optimize_event_latches(text, channels, size):
    if size <= 0:
        return text
    clocks = []
    for i, offset in enumerate(range(0, len(channels), size)):
        group = channels[offset:offset+size]
        match = " | ".join(f"(ev_ch == 7'd{channel})" for channel in group)
        dirty = " | ".join(f"hit{channel}" for channel in group)
        clock = f"hit_clock_{i}"
        clocks.append(f"  wire {clock};\n"
                      f"  `NEAT_ICG(u_hitgroup_{i}, event_clock, reset | (tick & ({dirty})) | (take_event & ({match})), {clock})")
        for channel in group:
            old = f"  reg hit{channel};\n  always @(posedge event_clock) begin"
            new = f"  reg hit{channel};\n  always @(posedge {clock}) begin"
            text = replace_one(text, old, new)
    insert = text.index("  always @* begin\n    case (feature_index)")
    return text[:insert] + "\n".join(clocks) + "\n" + text[insert:]


PATTERN = re.compile(
    r"  reg \[(\d+):0\] (state_\d+_\d+);\n"
    r"  always @\(posedge tick_clock\) begin\n"
    r"    if \(reset\) \2 <= \d+'d0;\n"
    r"    else \2 <= \2 - \(\2 >> (\d+)\) \+ \{\d+'d0,(hit\d+),8'd0\};\n"
    r"  end"
)


def split_history(text):
    def replace(match):
        high, state, shift, hit = match.groups()
        width = int(high) - 7
        lead = f"""  reg [{high}:0] {state};
  wire [8:0] {state}_leak = {state}[{high}:{shift}];
  wire [8:0] {state}_low = {{1'b0, {state}[7:0]}} - {{1'b0, {state}_leak[7:0]}};
  wire {state}_debit = {state}_leak[8] | {state}_low[8];
  wire {state}_change = {hit} ^ {state}_debit;
  wire [{width-1}:0] {state}_delta = !{state}_change ? {width}'d0 :
                                         {hit} ? {width}'d1 : {{{width}{{1'b1}}}};
"""
        return lead + f"""  always @(posedge tick_clock)
    {state}[7:0] <= reset ? 8'd0 : {state}_low[7:0];
  always @(posedge tick_clock)
    {state}[{high}:8] <= reset ? {width}'d0 : {state}[{high}:8] + {state}_delta;"""

    result, count = PATTERN.subn(replace, text)
    if count < 1:
        raise ValueError("Missing required temporal history states")
    return result


WORD = re.compile(r'^  reg \[(\d+):0\] (state_[1-4]_(\d+));$', re.M)


def word_layout(source):
    words = [(int(msb), name, int(channel)) for msb, name, channel in WORD.findall(source)]
    if not words or any(msb not in (10, 12, 14, 16) for msb, _, _ in words):
        raise ValueError('Unexpected adopted forest-history geometry')
    return words


def optimize_high_word_clock(source):
    words = word_layout(source)
    channel_words = defaultdict(list)
    for _, word, channel in words:
        channel_words[channel].append(word)
    channels = sorted(channel_words)
    groups = [[word for channel in channels[i:i + 2] for word in channel_words[channel]]
              for i in range(0, len(channels), 2)]
    clock_by_word = {word: f'high_clock_{group}' for group, members in enumerate(groups) for word in members}
    gates = []
    for group, members in enumerate(groups):
        enable = ' | '.join(f'{name}_change' for name in members)
        gates.append(f'  `NEAT_ICG(u_high_{group}, tick_clock, reset | ({enable}), high_clock_{group})')
    for msb, state, _ in words:
        count = msb - 7
        delta = (f"  wire [{count-1}:0] {state}_delta = !{state}_change ? {count}'d0 :\n"
                 f"                                         hit{state.split('_')[-1]} ? {count}'d1 : {{{count}{{1'b1}}}};")
        if source.count(delta) != 1:
            raise ValueError(f'Unexpected upper-state increment for {state}')
        new_adder = f'''  wire [{count}:0] {state}_toggle;
  wire [{count-1}:0] {state}_next_high;
  assign {state}_toggle[0] = {state}_change;
  for (genvar b=0; b<{count}; b=b+1) begin : g_{state}_sum
    assign {state}_next_high[b] = {state}[b+8] ^ {state}_toggle[b];
    assign {state}_toggle[b+1] = {state}_toggle[b] & ({state}[b+8] ^ {state}_debit);
  end'''
        source = source.replace(delta, new_adder)
        port = f'{state}[{msb}:8]'
        old = f"  always @(posedge tick_clock)\n    {port} <= reset ? {count}'d0 : {port} + {state}_delta;"
        updated = (f"  always @(posedge {clock_by_word.get(state, 'tick_clock')})\n"
                   f"    {port} <= reset ? {count}'d0 : {state}_next_high;")
        if source.count(old) != 1:
            raise ValueError(f'Unexpected upper-state clock for {state}')
        source = source.replace(old, updated)
    marker = '  always @* begin\n    case (feature_index)'
    if source.count(marker) != 1:
        raise ValueError('Missing adopted history feature mux')
    anchor = '  wire event_clock, tick_clock;'
    high_clocks = '\n'.join(f'  wire high_clock_{group};' for group in range(len(groups)))
    if groups:
        source = source.replace(anchor, anchor + '\n' + high_clocks)
    return source.replace(marker, '\n'.join(gates) + '\n' + marker)


def emit(out, forest, limit):
    used = feature_ids([{**tree, "columns": tree["columns"][:limit]} for tree in forest])
    channels = sorted({channel for _, channel in requirements(used)})
    basic = generate_features(used)
    gated = optimize_event_latches(basic, channels, 12)
    path = out / "forest_features.sv"
    path.write_text(optimize_high_word_clock(split_history(gated)))
