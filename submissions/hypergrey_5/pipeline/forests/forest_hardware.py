"""Build the optimized shared forest ROM and pack per-session gain words."""

import json
import re

import numpy as np

from expert_forest import SESSIONS
from joint_leaves import model


def nodes(tree, number, node=0):
    columns = tree["columns"][number]
    yield node
    if columns[node] >= 0:
        yield from nodes(tree, number, 2 * node + 1)
        yield from nodes(tree, number, 2 * node + 2)


def terminal_at(columns, node):
    left = 2 * node + 1
    return columns[node] >= 0 and columns[left] < 0 and columns[left + 1] < 0


def leaf2(pair):
    x, y = map(int, pair)
    assert -128 <= x < 128 and -128 <= y < 128
    return ((x & 255) << 8) | (y & 255)


def root_groups(trees, count):
    groups = {}
    for tree in range(count):
        columns = trees["columns"][tree]
        root = int(columns[0])
        if root < 0 or terminal_at(columns, 0):
            # A root that itself returns an output cannot share a continuation.
            groups[(tree,)] = [tree]
            continue
        feature = int(trees["features"][root])
        threshold = int(trees["cuts"][root, trees["thresholds"][tree, 0]])
        groups.setdefault((feature, threshold), []).append(tree)
    return tuple(groups.values())


def emit(destination, reuse_roots, run):
    config, forest = model(run)
    destination.mkdir(parents=True, exist_ok=True)
    cuts = config["cuts"]["routed"]
    limit = [config["sessions"][name]["selected"]["routed"]["trees"] for name in SESSIONS]
    if len(set(limit)) != 1 or not 1 <= limit[0] <= 63:
        raise ValueError("Root-reuse ROM requires a fixed supported tree limit across sessions")
    primary, paired = {}, {}
    reuse_next = set()
    skipped_by_arm = []
    before, n_terminal = 0, 0
    bounds = []
    for arm, trees in enumerate(forest):
        maximum = np.zeros(2, dtype=np.int64)
        groups = root_groups(trees, limit[arm]) if reuse_roots else [[i] for i in range(limit[arm])]
        sequence = [(tree, pos > 0, pos + 1 < len(group))
                    for group in groups for pos, tree in enumerate(group)]
        skipped_by_arm.append(sum(previous_matches for _, previous_matches, _ in sequence))
        for address_tree, (tree, previous_matches, next_matches) in enumerate(sequence):
            columns = trees["columns"][tree]
            leaves = trees["leaves"][tree]
            visited = list(nodes(trees, tree))
            before += len(visited)
            maximum += np.max(np.abs(leaves[[n for n in visited if columns[n] < 0]]), axis=0)
            tree_address = (arm << 6) | address_tree
            if next_matches:
                reuse_next.add(tree_address)
            suppressed = {0} if previous_matches else set()
            for node in visited:
                if node in suppressed:
                    continue
                address = (tree_address << 4) | node
                if columns[node] < 0:
                    primary[address] = (1 << 22) | leaf2(leaves[node])
                    continue
                feature = int(trees["features"][columns[node]])
                threshold = int(trees["cuts"][columns[node], trees["thresholds"][tree, node]])
                # 11 signed bits cover all taps: electrode recurrences/contrasts,
                # signed velocity context, and the largest 8 x 127 population sum.
                assert -1024 <= threshold < 1024 and 0 <= feature < 1254
                primary[address] = (feature << 11) | (threshold & 2047)
                if terminal_at(columns, node):
                    left = 2 * node + 1
                    right = left + 1
                    primary[address] |= 1 << 23
                    paired[address] = (leaf2(leaves[left]) << 16) | leaf2(leaves[right])
                    suppressed.update((left, right))
                    n_terminal += 1
        assert np.max(maximum) < 4096
        bounds.append(maximum.tolist())

    def case(entries, bits, name, default):
        return ["always @* begin", "    case (address)",
                *[f"        12'h{k:03x}: {name} = {bits}'h{v:0{bits // 4}x};" for k, v in sorted(entries.items())],
                f"        default: {name} = {bits}'h{default:x};", "    endcase", "end"]

    header = ["module forest_rom(input wire [11:0] address, output wire is_leaf, terminal,",
              *(["    output reg reuse_next_root,"] if reuse_roots else []),
              "    output wire [10:0] index, output wire signed [10:0] cut,",
              "    output wire signed [7:0] left_x, left_y, right_x, right_y);",
              "reg [23:0] core;", "reg [31:0] both;"]
    footer = ["assign is_leaf = core[22];", "assign terminal = core[23];",
              "assign index = core[21:11];", "assign cut = core[10:0];",
              "assign left_x = terminal ? both[31:24] : core[15:8];",
              "assign left_y = terminal ? both[23:16] : core[7:0];",
              "assign right_x = both[15:8];", "assign right_y = both[7:0];",
              "endmodule", ""]
    reuse_logic = []
    if reuse_roots:
        reuse_logic.extend(["always @* begin", "    case (address[11:4])"])
        if reuse_next:
            reused_addresses = ", ".join(f"8'h{word:02x}" for word in sorted(reuse_next))
            reuse_logic.append(f"        {reused_addresses}: reuse_next_root = 1'b1;")
        reuse_logic.extend(["        default: reuse_next_root = 1'b0;", "    endcase", "end"])
    (destination / "forest_rom.sv").write_text("\n".join(header + case(primary, 24, "core", 1 << 22)
                                                        + case(paired, 32, "both", 0) + reuse_logic + footer))
    (destination / "forest_parameters.svh").write_text(f"localparam [8:0] CUT0 = 9'd{cuts[0]}, CUT1 = 9'd{cuts[1]};\n")
    meta = dict(frozen_trees=limit, original_reachable_records=before, fused_reachable_records=len(primary),
                fused_terminal_payloads=n_terminal, maximum_any_path_sum_bounds=bounds,
                frozen_leaf_bits=8, accumulator_bits=13)
    if reuse_roots:
        meta["reused_root_predicates_by_expert"] = skipped_by_arm
    (destination / "rom-proof.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(meta, flush=True)


def prepare_model(expert_fit, fit, choice, work):
    config, forest = model(expert_fit)
    picked = json.loads((fit / "frozen.json").read_text())["selected"][choice]
    limit = picked["budget"]
    updated = np.load(fit / f"{choice}-leaves.npy", allow_pickle=False)
    work.mkdir(parents=True, exist_ok=True)
    for session, gains in picked["gains"].items():
        frozen = config["sessions"][session]["selected"]["routed"]
        frozen["trees"] = limit
        frozen["gains"] = gains
    forest = [{**tree, "leaves": new} for tree, new in zip(forest, updated, strict=True)]
    (work / "frozen.json").write_text(json.dumps(config, indent=2) + "\n")
    np.savez_compressed(work / "forests.npz", **{f"routed_{arm}_{key}": value
                       for arm, tree in enumerate(forest) for key, value in tree.items()})
    return picked, forest


def encode_image(original, gains):
    mask = sum(int(g[axis]) << (12 * axis + 4 * arm) for axis in range(2) for arm, g in enumerate(gains))

    def substitute(match):
        physical = int(match[1], 16)
        return f"@1c02 1{(physical & 0xff000000) | mask:08x}"

    result, count = re.subn(r"^@1c02 1([0-9a-f]{8})$", substitute, original, flags=re.M)
    if count != 1:
        raise ValueError("Could not locate the fixed forest configuration row")
    return result
