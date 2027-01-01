"""IrajPatel: the bits of the loadable parameters that are the same in the images of all three sessions.

The circuit keeps such a bit as a constant instead of a flip-flop (a hardwired weight, as RULES.md section 5 allows:
the pipeline generates it from its own trained numbers). The flip-flop still loads the image, but nothing reads it,
so the synthesis removes it. Covered: the filter bank's input projection rows and read-out words, and the read-out
words of the two memory networks. The result is the same text for the three sessions.

Usage (on generated files): const_bits.py <rtl/gen dir>   rewrites the defines in every session's config headers.
"""
import re
import sys
from pathlib import Path

MEM = (0xC00, 0x1000)


def masks(images, first, nbits):
    """bit b of a vector stored in words first, first+1, ...: (mask of the constant bits, their values)"""
    m = v = 0
    for b in range(nbits):
        a, k = first + b // 32, b % 32
        vals = {(img[a] >> k) & 1 if a in img else None for img in images}
        if len(vals) == 1 and None not in vals:
            m |= 1 << b; v |= vals.pop() << b
    return m, v


def defines(images, P, WB, NR, NRO, mem_bits):
    """images: one {address: word} per session. mem_bits: read-out bits of each memory network (6 * CB * H)."""
    wpr = (P * WB + 31) // 32; rb = P * WB; out = {}
    wm = wv = 0
    for r in range(NR):                                                  # a row: the low P*WB bits of wpr words
        m, v = masks(images, wpr * r, rb); wm |= m << (rb * r); wv |= v << (rb * r)
    out["neat_config.vh"] = {"NEAT_FB_WCM": (NR * rb, wm), "NEAT_FB_WCV": (NR * rb, wv)}
    m, v = masks(images, NR * wpr, NRO * 32)
    out["neat_config.vh"].update({"NEAT_FB_RCM": (NRO * 32, m), "NEAT_FB_RCV": (NRO * 32, v)})
    for name, base, n in zip(("neat_mem", "neat_mem2"), MEM, mem_bits):
        w = 32 * ((n + 31) // 32); m, v = masks(images, base + 1, w)
        out[f"{name}_config.vh"] = {f"{name.upper()}_RCM": (w, m), f"{name.upper()}_RCV": (w, v)}
    return {f: "".join(f"`define {k} {w}'h{x:0{(w + 3) // 4}x}\n" for k, (w, x) in d.items()) for f, d in out.items()}


def count(text):
    return sum(bin(int(x, 16)).count("1") for k, x in re.findall(r"`define (\w+CM) \d+'h([0-9a-f]+)", text))


def read_image(path):
    return {int(a, 16): int(d, 16) for a, d in re.findall(r"^@([0-9a-f]{4}) ([0-9a-f]{8})", Path(path).read_text(), re.M)}


def main():
    gen = Path(sys.argv[1]); sessions = sorted(p.name for p in gen.iterdir() if (p / "neat_weights.hex").exists())
    images = [read_image(gen / s / "neat_weights.hex") for s in sessions]
    cfg = (gen / sessions[0] / "neat_config.vh").read_text(); mc = [(gen / sessions[0] / f"{n}_config.vh").read_text() for n in ("neat_mem", "neat_mem2")]
    g = lambda t, k: int(re.search(rf"`define {k} (\d+)", t).group(1))
    P, H2 = g(cfg, "NEAT_FB_P"), g(cfg, "NEAT_FB_H2")
    mem_bits = [6 * g(mc[0], "NEAT_MEM_CB") * g(mc[0], "NEAT_MEM_H"), 6 * g(mc[0], "NEAT_MEM_CB") * g(mc[1], "NEAT_MEM2_H")]
    d = defines(images, P, 4, 97, (48 * H2 + 31) // 32, mem_bits)
    for s in sessions:
        for f, text in d.items():
            p = gen / s / f; t = p.read_text()
            t = re.sub(r"`define \w+C[MV] \d+'h[0-9a-f]+\n", "", t)        # earlier masks out
            i = t.rfind("`endif")
            t = t[:i] + text + t[i:] if t.rstrip().endswith("`endif") else t + text
            p.write_text(t, newline="\n")
    print({f: count(t) for f, t in d.items()}, "constant bits")


if __name__ == "__main__":
    main()
