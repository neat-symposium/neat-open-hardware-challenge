"""Writes rtl/gen/<session>/ and the output constants of submission.json from the trained networks: python generate.py <session>.
neat_config.vh, neat_weights.vh and neat_rows.vh (everything the three sessions share) are the same for every session; neat_weights.hex holds
what the session loads: its read-in weights, its read-outs and its three settings."""

import sys
import os
import json
import numpy as np
import common as C

BASE = os.path.dirname(os.path.abspath(__file__)) + "/.."
MARGIN = 1.15  # head room of every word beyond the largest value seen
LOADS = 10  # loads of a line before it gets one more buffer
GL, GR = 2, 8  # inputs per table module, parts of the tables


def bits(lo, hi, margin=MARGIN):
    """signed width that holds the range with the margin"""
    n = 1
    while -(1 << (n - 1)) > lo * margin or (1 << (n - 1)) - 1 < hi * margin:
        n += 1
    return n


def pack(v, w):
    return "%d'h%x" % (len(v) * w, sum((int(x) & ((1 << w) - 1)) << (w * i) for i, x in enumerate(v)))


ROWS = "`ifdef NEAT_SYNTH\n  wire [%s:0] p; assign p = ~r;\n`else\n  wire [%s:0] p; assign p = r;\n`endif\n"  # the rows come active low in the cells
ORS = []  # text of the modules in neat_rows.vh


def matrix(q, src, out, M, G, whole=False):
    """or of the selected lines for every output bit: out[g] = |src[lines with M[:, g]]. G outputs per module, kept as a module of its own in synthesis: gates are
    shared inside a group only, so that the wires between them stay short. whole: the modules get all lines, also unused ones. Masks, and one driver for every
    vector (an entry of out is name[bit]): a simulator is many times faster with them than with vectors that are put together bit by bit"""
    use = np.arange(len(M)) if whole else np.flatnonzero(M.any(1))
    N = len(use)
    o = f"  wire [{N - 1}:0] {q}; assign {q} = {src if whole else '{' + ', '.join(f'{src}[{i}]' for i in use[::-1]) + '}'};\n"
    M = M[use]
    to = {}
    for g in range(0, M.shape[1], G):
        m = M[:, g : g + G]
        U = m.shape[1]
        n = f"{q}_{g // G}"
        o += f"  wire [{U - 1}:0] {n}o; wire [{N - 1}:0] {n}r; fb_fani #(.W({N})) f_{n} (.a({q}), .x({n}r)); {n} u_{n} (.r({n}r), .q({n}o));\n"
        for u in range(U):
            a, b = out[g + u].split("[")
            to.setdefault(a, {})[int(b[:-1])] = f"{n}o[{u}]"
        ORS.append(
            f"(* keep_hierarchy *) module {n} (input wire [{N - 1}:0] r, output wire [{U - 1}:0] q);\n{ROWS % (N - 1, N - 1)}  assign q = {{"
            + ", ".join(f"|(p & {N}'h{sum(1 << int(i) for i in np.flatnonzero(m[:, u])):x})" if m[:, u].any() else "1'b0" for u in range(U)[::-1])
            + "};\nendmodule\n"
        )
    for a, v in to.items():
        assert sorted(v) == list(range(len(v)))
        o += f"  assign {a} = {{{', '.join(v[b] for b in range(len(v))[::-1])}}};\n"
    return o


def tables(q, M, G, h):
    """or tables like matrix(), for a region: every row of M has a line in r. G outputs per module. h: name of the output; returns the text of the instances and
    the loads of every row line per module"""
    R = len(M)
    o = ""
    T = []
    load = []
    for g in range(0, M.shape[1], G):
        m = M[:, g : g + G]
        U = m.shape[1]
        n = f"{q}_{g // G}"
        o += f"  wire [{U - 1}:0] {n}o; {n} u_{n} (.r({n}r), .q({n}o));\n"
        T.append(f"{n}o")
        load.append((n, (m != 0).sum(1)))
        ORS.append(
            f"(* keep_hierarchy *) module {n} (input wire [{R - 1}:0] r, output wire [{U - 1}:0] q);\n{ROWS % (R - 1, R - 1)}  assign q = {{"
            + ",\n    ".join(
                f"|(p & {R}'h{sum(1 << int(i) for i in np.flatnonzero(m[:, x])):x})" if m[:, x].any() else "1'b0" for x in range(U)[::-1]
            )
            + "};\nendmodule\n"
        )
    return o + f"  assign {h} = {{{', '.join(T[::-1])}}};\n", load


def region(n, tabs, H):
    """a part of the tables with row lines of its own, made on the spot from the 16 + H / 16 lines of the unit and the lines of the kinds: few lines run over the
    whole chip, and only the rows that are read switch. tabs: (output, table, G); row i + H j of a table is unit i for the kind j"""
    o, load = zip(*(tables(f"{n}{h}", M, G, h) for h, M, G in tabs if M.shape[1]))
    o = "".join(o)
    load = sum(load, [])
    L = tabs[0][1].shape[0] // H
    R = L * H
    c = []
    at = [[] for _ in load]
    B = H // 16
    for i in range(R):  # a line with more loads than a cell may have gets a buffer for every ten of them
        b, left = 0, 0
        for j, (_, v) in enumerate(load):
            if v[i] > left and left < LOADS:
                b += 1
                left = LOADS
            left -= v[i]
            at[j].append((i, max(b, 1) - 1))
        c.append(b)
    ks = [j for j in range(L * B) if any(c[16 * j : 16 * j + 16])]
    own = {j: i // 9 for i, j in enumerate(ks)}
    w = sum(np.array([v for _, v in load]))  # nine groups of rows share a copy of the 16 lines
    need = [sorted({j // B for j in ks[9 * i : 9 * i + 9]}) for i in range((len(ks) + 8) // 9)]  # kinds of the rows of a copy
    need = [
        sorted(set(x) | {y for v in x if v >= MK and (v - MK) % 4 for y in range(v - (v - MK) % 4 + 1, v - (v - MK) % 4 + 4)}) for x in need
    ]  # r, z and c take turns: their copies stay on for all three
    row = "".join(
        f"  wire [15:0] ul{i}; fb_fang #(.W(16)) y{i} (.e({' | '.join(f'l[{x}]' for x in e)}), .a(ul), .x(ul{i}));\n" for i, e in enumerate(need)
    ) + "".join(
        f"  wire k{j}_{h}; esd_and x{j}_{h} (.a(uh[{j % B}]), .b(l[{j // B}]), .x(k{j}_{h}));\n"
        for j in ks
        for h in (0, 1)
        if any(c[16 * j + 8 * h : 16 * j + 8 * h + 8])
    )
    for i in range(R):
        if c[i] == 0:
            continue
        x = f".a(ul{own[i // 16]}[{i % 16}]), .b(k{i // 16}_{i % 16 // 8})"
        row += f"  wire [{c[i] - 1}:0] v{i}; " + (
            f"fb_row #(.B({int(w[i] > 5)})) w{i} ({x}, .x(v{i}));\n"
            if c[i] == 1
            else f"wire r{i}; esd_and w{i} ({x}, .x(r{i})); fb_fani #(.W({c[i]})) f{i} (.a({{{c[i]}{{r{i}}}}}), .x(v{i}));\n"
        )
    row += "".join(
        f"  wire [{R - 1}:0] {m}r; assign {m}r = {{{', '.join(f'v{i}[{b}]' if c[i] else chr(49) + chr(39) + 'b1' for i, b in a[::-1])}}};\n"
        for (m, _), a in zip(load, at)
    )
    ALL = np.concatenate([M for _, M, _ in tabs if M.shape[1]], 1) != 0
    W = ALL.shape[1]
    enc = (
        lambda v, n: "{"
        + ", ".join("|(" + v + f" & {n}'h{sum(1 << x for x in range(n) if x >> b & 1):x})" for b in range(max(1, (n - 1).bit_length()))[::-1])
        + "}"
    )
    sim = (
        f"  // the simulator reads the row of the unit from a table\n  reg [{W - 1}:0] rom [0:{(1 << L.bit_length() if L & L - 1 else L) * H - 1}];\n  integer i;\n  initial begin\n    for (i = 0; i < {(1 << L.bit_length() if L & L - 1 else L) * H}; i = i + 1) rom[i] = {W}'d0;\n"
        + "".join(f"    rom[{x}] = {W}'h{sum(1 << int(y) for y in np.flatnonzero(ALL[x])):x};\n" for x in np.flatnonzero(ALL.any(1)))
        + "  end\n"
    )
    sim += f"  reg [{W - 1}:0] q;\n  always @* q = (|l & |uh & |ul) ? rom[{{{enc('l', L)}, {enc('uh', B)}, {enc('ul', 16)}}}] : {W}'d0;\n"
    at0 = 0
    for h, M, _ in tabs:
        if M.shape[1]:
            sim += f"  assign {h} = q[{at0} +: {M.shape[1]}];\n"
            at0 += M.shape[1]
    ORS.append(
        f"module {n} (input wire [15:0] ul, input wire [{B - 1}:0] uh, input wire [{L - 1}:0] l, "
        + ", ".join(f"output wire [{M.shape[1] - 1}:0] {h}" for h, M, _ in tabs)
        + ");\n`ifdef NEAT_SYNTH\n"
        + row
        + o
        + "`else\n"
        + sim
        + "`endif\nendmodule\n"
    )


def split(P, c, B, PS, T, W):
    """splits the read-in weights P (session, row, column) into a fixed part out of T (W bits) for every column and a loaded part of B bits, P = fixed + (loaded << PS),
    so that the circuit is smallest. Columns with the same number in c share the loaded part. A loaded bit with the same value in all sessions is wired, two loaded
    bits of a weight that are always equal share one flip-flop. Returns the fixed part and the loaded part (session, row, group)"""
    F = np.zeros(P.shape[1:], int)
    O = np.zeros((len(P), P.shape[1], c.max() + 1), int)
    for g in range(c.max() + 1):
        i = np.flatnonzero(c == g)
        cost = np.full(len(F), 1e9)
        for t in T:
            L = P[:, :, i[0]] - t >> PS
            f = P[:, :, i] - (L << PS)[:, :, None]
            ok = (f == f[0]).all((0, 2)) & (f[0] >= min(T)).all(1) & (f[0] <= max(T)).all(1) & ((L >= -(1 << B - 1)) & (L < 1 << B - 1)).all(0)
            b = [L >> n & 1 for n in range(B)]
            v = 0.6 * sum(f[0] >> n & 1 for n in range(W)).sum(1)
            for n in range(B):
                one, live = (b[n] == 1).all(0), (b[n] != b[n][0]).any(0)
                two = np.any([(b[n] == b[m]).all(0) for m in range(n)], 0) if n else np.zeros(len(F), bool)
                v = v + 0.6 * one + np.where(live, np.where(two, 0.7, 1.95), 0)
            m = ok & (v < cost - 1e-9)
            cost = np.where(m, v, cost)
            F[np.ix_(m, i)] = f[0][m]
            O[:, m, g] = L[:, m]
        assert (cost < 1e9).all(), "columns %s do not share a loaded part" % i
    return F, O


def loaded(p, s, L, B):
    """reads the loaded part L (session, row, lane) of the row that is selected by the lines s: which of the loaded bits every output needs, see split()"""
    K = L.shape[2]
    W = 32 * ((B * K + 31) // 32)
    o = []
    n = np.zeros(96, int)
    c = 0
    new = lambda: f"  wire [95:0] s{c}; fb_fan #(.W(96)) f{c} (.a(s), .x(s{c}));\n"
    o.append(new())
    for k in range(K):
        for i in range(B):
            b = L[:, :, k] >> i & 1
            own = [next((j for j in range(i) if (b[:, r] == (L[:, r, k] >> j & 1)).all()), i) for r in range(96)]
            live = [r for r in range(96) if (b[:, r] != b[0, r]).any()]
            one = [r for r in range(96) if b[:, r].all()]
            assert live
            n[live + one] += 1
            if n.max() > LOADS:
                c += 1
                n[:] = 0
                n[live + one] = 1
                o.append(new())
            o.append(
                f"  fb_read #(.N({len(live)}), .O({max(len(one), 1)})) c{B * k + i} (.m({{{', '.join(f'm[{W * r + B * k + own[r]}]' for r in live)}}}), .s({{{', '.join(f's{c}[{r}]' for r in live)}}}), .o({'{' + ', '.join(f's{c}[{r}]' for r in one) + '}' if one else chr(49) + chr(39) + 'b0'}), .q(q[{B * k + i}]));\n"
            )
    ORS.append(f"module {p}rd (input wire [{96 * W - 1}:0] m, input wire [95:0] s, output wire [{B * K - 1}:0] q);\n" + "".join(o) + "endmodule\n")
    return f"  {p}rd u_{p}rd (.m({p}pm), .s({s}), .q({p}pr));\n"


def tree(n, N, W, R, M=3):
    """adder tree as a module: sum of N inputs (a sign and W - 1 bits), each times its weight (2 M lines, see fb_mul), modulo 2^R. Positive and negative products have
    a tree of their own, so that small numbers switch few bits; the difference is taken at the end. The sum leaves the tree as two words. Full adders take the three earliest bits of a column first,
    so that all paths are about equally long and little switches twice"""
    import heapq

    B = W + M - 2
    o = [
        f"module {n} (input wire g, input wire [{N * W - 1}:0] d, "
        + f"input wire [{2 * M * N - 1}:0] l, output wire [{2 * R - 1}:0] s);\n`ifndef NEAT_SYNTH\n  // the simulator adds up the products once per pulse; they stay until the next one\n  integer i; reg signed [{R - 1}:0] t; reg [{2 * M - 1}:0] w; reg [{W - 1}:0] x;\n"
        f"  always @(posedge g) begin\n    t = 0;\n    for (i = 0; i < {N}; i = i + 1) begin\n      w = l[{2 * M} * i +: {2 * M}];\n      if (|w) begin x = d[{W} * i +: {W}]; if ({' | '.join(f'w[{2 * m + 1}]' for m in range(M))} ? ~x[{W - 1}] : x[{W - 1}]) t = t - (x[{W - 2}:0] << {{{'|w[5:4], |w[3:2]' if M == 3 else '1' + chr(39) + 'b0, |w[3:2]'}}}); else t = t + (x[{W - 2}:0] << {{{'|w[5:4], |w[3:2]' if M == 3 else '1' + chr(39) + 'b0, |w[3:2]'}}}); end\n    end\n  end\n  assign s = {{{R}'d0, t}};\n`else\n",
        f"  wire [{(N + LOADS - 1) // LOADS - 1}:0] gc; fb_fan #(.W({(N + LOADS - 1) // LOADS})) f_g (.a({{{(N + LOADS - 1) // LOADS}{{g}}}}), .x(gc));\n"
        + "".join(
            f"  wire [{B - 1}:0] p{i}, n{i}; fb_mul #(.W({W}), .Z({int(M == 3)}), .M({M})) w{i} (.g(gc[{i // LOADS}]), .d(d[{W * i} +: {W}]), .l(l[{2 * M * i} +: {2 * M}]), .p(p{i}), .n(n{i}));\n"
            for i in range(N)
        ),
    ]
    c = k = 0

    def reduce(col):  # to two bits per column
        nonlocal c, k
        two = []
        col.append([])
        for b in range(R):
            q = col[b]
            heapq.heapify(q)
            while len(q) > 2:
                x = [heapq.heappop(q) for _ in range(3)]
                t = max(v[0] for v in x) + 1
                o.append(f"  wire s{c}, c{c}; esd_fa f{c} (.a({x[0][2]}), .b({x[1][2]}), .c({x[2][2]}), .s(s{c}), .k(c{c}));\n")
                heapq.heappush(q, (t, k, f"s{c}"))
                heapq.heappush(col[b + 1], (t, k + 1, f"c{c}"))
                k += 2
                c += 1
            two.append(list(q))
        return two

    A, S = (reduce([[(0, 1000 * i + b, f"{y}{i}[{b}]") for i in range(N)] if b < B else [] for b in range(R)]) for y in "pn")
    end = reduce(
        [A[b] + [(t, u, "~" + v) for t, u, v in S[b]] + [(0, -1, "1'b1")] * (2 - len(S[b])) + ([(0, -2, "1'b1")] if b == 1 else []) for b in range(R)]
    )  # a - b = a + ~b + 1 for both words of the negative sum
    two = [[v[2] for v in q] + ["1'b0"] * (2 - len(q)) for q in end]
    o.append(f"  assign s = {{{', '.join(v[1] for v in two[::-1])}, {', '.join(v[0] for v in two[::-1])}}};\n`endif\nendmodule\n")
    ORS.append(f"// {c} full adders\n" + "".join(o))
    return c


def front(d):
    """text of the filter bank: constants, instance, read-in weights; the loaded part of these weights per session"""
    kd, sh, gi = C.kinds()
    NG = len(C.FILTERS)
    KB = C.K // NG
    lo, hi = d["range"]
    first = np.r_[True, np.diff(gi) > 0]
    two = np.flatnonzero(~first)
    w = lambda m: bits(-m - 1, m + 1)
    PB, PS = int(d["bits"]), int(d["dq"]).bit_length() - 1
    P = np.stack([d[f"P|{k}"].astype(int) for k in range(3)])
    sh_p = d["c"].astype(int) if "c" in d else np.arange(C.K)
    KL = sh_p.max() + 1
    P0, L = split(P, sh_p, PB, PS, range(-8, 8), 4)
    Q = bits(P0.min(), P0.max(), 1)
    T = [" LDR".index(f[0]) for f in C.FILTERS]
    one = [w(int(d["state"][f])) for f in np.flatnonzero(first)]
    y = list(one)
    for f in two:
        y[gi[f]] = w(int(d["state"][f]))
    g = np.zeros((C.K, 2), int)
    a = np.zeros((3, C.K, 2), int)
    me = np.stack([C.mean(d, k) for k in range(3)]).astype(int)
    at = []  # every output: column, first or second of its column
    for f in range(len(kd)):
        for j in range(KB):
            i = f * KB + j
            p = gi[f] * KB + j, int(not first[f])
            at.append(10 * p[0] + 5 * p[1])
            g[p] = d["g"][i]
            a[:, p[0], p[1]] = 4 - 8 * me[:, i]
    b = a.reshape(3, -1, 1) >> np.arange(11) & 1
    ld = (b != b[0]).any(0).ravel()
    b = b.reshape(3, -1)
    at_l = np.flatnonzero(ld)
    NW = (len(at_l) + 31) // 32  # bits of the means that differ between sessions: loaded
    v = np.concatenate([(L >> i & 1 != (L >> i & 1)[0]).any(0).T for i in range(PB)])
    CE = max(c for c in (1, 2, 3, 4) if len(v) % c == 0 and (c == 1 or c * v.sum(1).mean() <= 100))
    num = dict(
        CE=CE,
        FN=max(1, int(LOADS / v.reshape(len(v) // CE, -1).mean(0).max())),
        NG=NG,
        K=C.K,
        KL=KL,
        GF=C.GF,
        SM=max(one + y),
        NB=7,
        PB=PB,
        PS=PS,
        PF=Q,
    )
    vec = dict(
        BT=(T, 8),
        BK=([f[1] for f in C.FILTERS], 8),
        BR=([f[-1] for f in C.FILTERS], 8),
        SW=([v for x in zip(one, y) for v in x], 8),
        FG=(g.ravel(), 8),
        FC=(a[0].ravel(), 11),
        FM=(ld, 1),
    )
    cfg = ["localparam integer " + ", ".join(f"F_{n} = {v}" for n, v in num.items()) + ";"] + [
        f"localparam [{len(v) * b - 1}:0] F_{n} = {pack(v, b)};" for n, (v, b) in vec.items()
    ]
    W = 96 * 32 * ((PB * KL + 31) // 32)
    M = np.stack([P0 >> b & 1 for b in range(Q)], 2).reshape(96, -1) > 0
    e = {int(j): i for i, j in enumerate(at_l)}
    means = "assign F_fl = {" + ", ".join(f"F_fw[{e[j]}]" if j in e else "1'b0" for j in range(22 * C.K)[::-1]) + "};\n"
    means += (
        "".join(
            f"  fb_word #(.W({min(32, len(at_l) - 32 * i)})) u_fw{i} (.clk(C_ck[{i % 4}]), .en(F_cm & (cfg_addr[4:0] == {i})), .d(cfg_data[{min(32, len(at_l) - 32 * i) - 1}:0]), .q(F_fw[{32 * i} +: {min(32, len(at_l) - 32 * i)}]));\n"
            for i in range(NW)
        )
        + "  assign F_cm = cfg_valid & (cfg_addr[12:11] == 3);"
    )
    txt = (
        f"""  wire [95:0] F_s; wire [{W - 1}:0] F_pm; wire [{PB * KL - 1}:0] F_pr; wire [{PB * C.K - 1}:0] F_pc; assign F_pc = {{{', '.join(f'F_pr[{PB * g} +: {PB}]' for g in sh_p[::-1])}}}; wire [{Q * C.K - 1}:0] F_p; wire [{10 * C.K - 1}:0] F_x;
  wire [{22 * C.K - 1}:0] F_fl; wire [{max(32 * NW, 1) - 1}:0] F_fw; wire F_cm; {means}
  esd_cg c_f (.clk(clk), .en(reset | rst_c | ~rstn | cfg_valid | tick | ev_valid | ev1 | busy_f | done), .gclk(F_ck));      // no clock while the engine works
  fbf #({", ".join(f".{n}(F_{n})" for n in list(num) + list(vec))}) u0 (
    .vck(C_ck[4]), .vs_o(F_vs), .clk(F_ck), .cclk(C_ck), .rstn(rstn), .cfg_v(cfg_valid & (cfg_addr[12:11] == 0)), .cfg_a(cfg_addr[9:0]), .cfg_d(cfg_data), .ev(ev_valid), .ev_ch(ev_ch), .start(tick), .run(run), .busy(busy_f),
    .p0_s(F_s), .p0(F_p), .pm(F_pm), .pr(F_pc), .x(F_x), .fl(F_fl), .go(go), .skip(skip), .done(done));
"""
        + matrix("F_qp", "F_s", [f"F_p[{i}]" for i in range(Q * C.K)], M, 6 * Q)
        + loaded("F_", "F_s", L, PB)
    )
    print("front", "loaded bits of the means", len(at_l), num, "states", one, y)
    return cfg, txt, L & (1 << PB) - 1, PB, at, b[:, at_l]


def engine(d, T, at):
    """text of the engine: constants, instance, adder trees and weight tables; T: the recurrent parts, at: place of every x in the front's output"""
    V = lambda n: [t[n].astype(np.int64) for t in T]
    D = lambda n: d[n].astype(np.int64)
    wi, w, r, bi, si, sw, sr, bg = (V(n) for n in ("wi", "w", "r", "bi", "si", "sw", "sr", "B"))
    (NX, H), (H1, H2) = wi[0].shape, D("w2").shape
    MP = H1 // 128
    H1 //= MP
    H2 //= MP
    w1, w2 = ([D("w1")[:, H1 * i : H1 * (i + 1)] for i in range(MP)], [D("w2")[H1 * i : H1 * (i + 1), H2 * i : H2 * (i + 1)] for i in range(MP)])
    assert sum(abs(x).sum() for x in w2) == abs(D("w2")).sum(), "w2 is not made of blocks"
    lo, hi = d["range"]
    code = np.arange(H) + 32 * (np.arange(H) >= 64) * (H == 96)
    global MK
    PP = len(T)
    MK = 2 * MP
    NL = MK + 4 * PP + (H1 > 128)
    assert (
        H in (96, 128)
        and (H1 == 128 or H1 == 160 and MP == 1)
        and NX <= 128
        and np.min(sw) >= 3
        and abs(np.array(r)).max() <= 2
        and max(abs(lo[6]), hi[6]) * MARGIN < 1 << 15
        and C.V1 == 4
        and C.V2 == 5
    )
    o = np.stack([np.concatenate(readouts(d, T, k)[0]) for k in range(3)]) & 31
    o = np.concatenate([o[..., i : i + 1] >> np.arange(5) & 1 for i in (0, 1)], 2).reshape(3, -1)
    live = (o != o[0]).any(0)  # read-out bits: x, then y of every unit
    AV, AU = (max(bits(lo[i], hi[i]) for i in j) for j in ((1, 2, 3, 4), (5,)))
    top = [bits(np.min(x), np.max(x), 1) for x in (D("B1"), D("B2"), bi, bg)]
    BI, BW = max(top), top[3]
    SH = int(PP > 1 and all((x == v[0]).all() for v in (wi, bi, si) for x in v))
    num = dict(NX=NX, H1=H1, H2=H2, H=H, MP=MP, PP=PP, SH=SH, AV=AV, AU=AU, BI=BI, BW=BW, PW=bits(lo[6], hi[6]))
    cfg = [
        "localparam integer " + ", ".join(f"E_{n} = {v}" for n, v in num.items()) + ";",
        f"localparam [{len(live) - 1}:0] E_OM = {pack(live, 1)}, E_OF = {pack(o[0] * ~live, 1)};",
    ]
    # tables: 128 lines (a unit has the line of its number in the counter) for each of the kinds M1, M2 of every main part and XP, r, z, c of every recurrent part; weights of all inputs of the trees A (x or v) and B (q)
    A, B, R = np.zeros((NL, 128, H1), np.int64), np.zeros((NL, 128, H), np.int64), np.zeros((NL, 128, BI + 5), np.int64)
    bit = lambda v, n: v[:, None] >> np.arange(n) & 1
    con = lambda b, s, q: np.concatenate([bit(b, BI), bit(s, 3), bit(q, 2)], 1)
    for i in range(MP):
        A[2 * i, :, :NX] = w1[i][:, :128].T
        A[2 * i + 1, :H2] = w2[i].T
        for j, l, u in ((0, "1", H1), (1, "2", H2)):
            x = slice(u * i, u * (i + 1))
            z = con(D("B" + l)[x], D("s" + l)[x], D("s" + l)[x] * 0)
            R[2 * i + j, : min(u, 128)] = z[:128]
            e = z if j == 0 else e
        if H1 > 128:
            A[NL - 1, 64 : H1 - 64, :NX] = w1[i][:, 128:].T
            R[NL - 1, 64 : H1 - 64] = e[128:]  # units above 127
    assert max(D("s1").max(), D("s2").max(), np.max(si), np.max(sw)) < 8
    for p in range(PP):
        if p == 0 or not SH:
            A[2 * MP + 4 * p, code, :NX] = wi[p].T
            R[2 * MP + 4 * p, code] = con(bi[p], si[p], si[p] * 0)
        for i in range(3):
            j = slice(i * H, (i + 1) * H)
            q = 2 * MP + 1 + 4 * p + i
            A[np.ix_([q], code, code)] = w[p][:, j].T
            B[q, code] = r[p][:, j].T
            R[q, code] = con(bg[p][j], sw[p][j], sr[p][j])
    A, B, R = (x.reshape(128 * NL, -1) for x in (A, B, R))
    six = [f * (1 << b) for b in range(3) for f in (1, -1)]
    ta, tb = (np.stack([W == v for v in s], 2) for W, s in ((A, six), (B, six[:4])))
    txt = f"""  wire [15:0] E_ul; wire [7:0] E_uh; wire E_hd, E_hb; wire [{NL - 1}:0] E_l; wire [{6 * H1 - 1}:0] E_a; wire [{4 * H - 1}:0] E_b; wire [{BI - 1}:0] E_kb; wire [2:0] E_sw; wire [1:0] E_sr; wire [{5 * H1 - 1}:0] E_ta; wire [{4 * H - 1}:0] E_tb; wire [{2 * AV - 1}:0] E_sa; wire [{2 * AU - 1}:0] E_sb;
  esd_cg c_e (.clk(clk), .en(go | skip | busy_e), .gclk(E_ck));      // no clock while it has nothing to do
  wire E_gru;
  esd_cg c_g (.clk(clk), .en(E_gru | ~rstn), .gclk(G_ck));
  fb_eng #({", ".join(f".{n}(E_{n})" for n in num)}, .OM(E_OM), .OF(E_OF), .YB(FB_YB)) u1 (
    .clk0(clk), .clk(E_ck), .gck(G_ck), .gru(E_gru), .cclk(C_ck), .rstn(rstn), .cfg_o(cfg_valid & (cfg_addr[12:11] == 1)), .cfg_h(cfg_addr[10:0]), .cfg_d(cfg_data[29:0]), .x({{{", ".join(f"F_x[{i} +: 5]" for i in at[::-1])}}}), .go(go), .st(st), .skip(skip),
    .busy(busy_e), .done(done), .yx(yx), .yy(yy), .hold(E_hd), .holdb(E_hb), .ul(E_ul), .uh(E_uh), .l(E_l), .ta(E_ta), .tb(E_tb), .sa(E_sa), .sb(E_sb), .k_b(E_kb), .k_sw(E_sw), .k_sr(E_sr));
  E_treea u_ta (.g(E_hd), .d(E_ta), .l(E_a), .s(E_sa));
  E_treeb u_tb (.g(E_hb), .d(E_tb), .l(E_b), .s(E_sb));
"""
    for g in range(GR):  # GR parts, each with its share of the inputs of both trees
        i, j, k, l = g * H1 // GR, (g + 1) * H1 // GR, g * H // GR, (g + 1) * H // GR
        region(f"E_g{g}", [("a", ta[:, i:j].reshape(128 * NL, -1), 6 * GL), ("b", tb[:, k:l].reshape(128 * NL, -1), 4 * GL)], 128)
        txt += f"  E_g{g} u_g{g} (.ul(E_ul), .uh(E_uh), .l(E_l), .a(E_a[{6 * j - 1}:{6 * i}]), .b(E_b[{4 * l - 1}:{4 * k}]));\n"
    region("E_gk", [("k", R > 0, 64)], 128)
    txt += "  E_gk u_gk (.ul(E_ul), .uh(E_uh), .l(E_l), .k({E_sr, E_sw, E_kb}));\n"
    fa = tree("E_treea", H1, 5, AV), tree("E_treeb", H, 4, AU, 2)
    tab = lambda n, A, B, f, t: ORS.append(
        f"// {t}\nmodule {n} (input wire [{A - 1}:0] a, output reg [{B - 1}:0] q);\n  always @* case (a)\n"
        + "".join(f"    {A}'d{i}: q = {B}'d{v};\n" for i, v in enumerate(f))
        + ("" if len(f) == 1 << A else f"    default: q = {B}'d{f[-1]};\n")
        + "  endcase\nendmodule\n"
    )
    tab("fb_inv", 3, 4, C.INV, "1 / t: 64 / (8.5 + a)")
    tab("fb_sig", 5, 5, C.SIG, "1 - sigmoid of a / 4, times 32")
    tab("fb_tanh", 5, 4, C.TANH, "tanh of a / 4, times 8")
    print(
        "engine",
        num,
        "loaded bits of the read-outs",
        int(live.sum()),
        "of",
        len(live),
        "weights",
        [int((x != 0).sum()) for x in (D("w1"), D("w2"), *wi, *w, *r)],
        "full adders",
        fa,
    )
    return cfg, txt


def readouts(d, T, k):
    """5-bit read-outs of all parts (-15 .. 15, those of the main part times 4), the output scale per axis for all, the offset: from pipeline/readout.py"""
    r = np.load(f"{BASE}/models/ro.npz")
    return np.split(r[f"O|{k}"], np.cumsum([len(d[f"O|{k}"])] + [len(t["w"]) for t in T])[:-1]), r[f"scale|{k}"], r[f"off|{k}"]


if __name__ == "__main__":
    s = sys.argv[1]
    k = C.SESSIONS.index(s)
    d, t = C.nets(f"{BASE}/models")
    o = f"{BASE}/rtl/gen/{s}"
    os.makedirs(o, exist_ok=True)
    head = "// generated by pipeline/generate.py; do not edit\n"
    c0, t0, L, PB, at, bm = front(d)
    c1, t1 = engine(d, t, at)
    O, sc, off = readouts(d, t, k)
    ro = np.concatenate(O)
    W = []
    for b in range(PB * L.shape[2]):
        v = sum(int(x) << r for r, x in enumerate(L[k, :, b // PB] >> b % PB & 1))
        W += [(3 * b + i, (v >> (32 * i)) & 0xFFFFFFFF) for i in range(3)]  # bit b of all electrodes
    W += (
        [(2048 + i // 3, sum(((int(x) & 31) | (int(y) & 31) << 5) << 10 * j for j, (x, y) in enumerate(ro[i : i + 3]))) for i in range(0, len(ro), 3)]
        + [(4096, C.RS[k] << 7 | C.SM[k] << 5 | C.S[k])]
        + [(6144 + i, sum(int(x) << j for j, x in enumerate(bm[k, 32 * i : 32 * i + 32]))) for i in range((bm.shape[1] + 31) // 32)]
    )
    for f, x in (
        ("neat_weights.hex", "".join("@%04x %08x\n" % w for w in W)),
        ("neat_config.vh", head + f"localparam integer FB_YB = {C.YB};\n" + "\n".join(c0 + c1) + "\n"),
        ("neat_rows.vh", head + "".join(ORS)),
        ("neat_weights.vh", head + t0 + t1),
    ):
        open(f"{o}/{f}", "w").write(x)
    j = json.load(open(BASE + "/submission.json"))
    j["sessions"].setdefault(s, {})["affine"] = dict(x=[float(sc[0]) / 2 ** C.SM[k], float(off[0])], y=[float(sc[1]) / 2 ** C.SM[k], float(off[1])])
    with open(BASE + "/submission.json", "w") as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
