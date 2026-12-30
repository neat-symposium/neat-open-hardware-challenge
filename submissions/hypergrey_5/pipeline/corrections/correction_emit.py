"""Apply regenerated correction constants to a generated candidate tree."""

import argparse
import json
from pathlib import Path
import re

import numpy as np

from correction_fit import LANES, TAPS


def replace_unique(text, pattern, replacement):
    output, count = re.subn(pattern, lambda _: replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"Expected one RTL or image field, found {count}: {pattern}")
    return output


def literal(value):
    value = int(value)
    return f"-26'sd{-value}" if value < 0 else f"26'sd{value}"


def scale(value):
    value = int(value)
    return f"{'<<<' if value >= 0 else '>>>'} {abs(value)}"


def observer_rtl(text, observer):
    for lane in LANES:
        center, shift = (observer[k][lane] for k in ("dot_center", "dot_shift"))
        text = replace_unique(text,rf"^wire signed \[25:0\] normalized_{lane} = .*;$",
                f"wire signed [25:0] normalized_{lane} = (input_{lane} - ({literal(center)})) {scale(shift)};")
    for lane, tap in enumerate(TAPS):
        center, shift = (observer[k][tap] for k in ("center", "shift"))
        text = replace_unique(text,rf"^wire signed \[7:0\] n{lane} = .*;$",
                f"wire signed [7:0] n{lane} = clip8((raw_{lane} - ({literal(center)})) {scale(shift)});")
    return text


def event_groups(atoms):
    lines = []
    for width in (3,12):
        positions = [i for i, a in enumerate(atoms) if a["width"]==width]
        if not positions:
            raise ValueError("Both deployed biphasic widths require at least one atom")
        n = len(positions)
        wires = ",".join(f"hits[{i}]" for i in reversed(positions))
        core = "biphasic_ring" if width==3 else "biphasic_banked_ring"
        args = f".W(3),.N({n})" if width==3 else f".N({n}),.ISOLATE_DATA(1)"
        lines.extend((f"  wire [{3*n-1}:0] u_{width};",
                      f"  wire [{n-1}:0] s_{width};",
                      f"  {core} #({args}) u_g{width}(.clk(clk),.reset(reset),.observe(observe),",
                      f"    .hits({{{wires}}}),.step(u_{width}),.changed(s_{width}));"))
        for j,i in enumerate(positions):
            lines.extend((f"  assign motion_step[{3*i}+:3]=u_{width}[{3*j}+:3];",
                          f"  assign changed[{i}]=s_{width}[{j}];"))
    return "\n".join(lines)


def emit(fit, rtl, image_dir):
    models = json.loads((fit/"frozen.json").read_text())
    atoms = models["tested"]["masked_selected"]["atoms"]
    with np.load(fit/"observer.npz",allow_pickle=False) as observer:
        path = rtl/"sparse_native_observer.sv"
        observer_text = observer_rtl(path.read_text(),observer)
    event = rtl/"event_biphasic.sv"
    event_text = replace_unique(event.read_text(),r"^  wire \[\d+:0\] u_3;\n(?:.|\n)*?(?=^  wire \[11:0\] coeff)",
                                event_groups(atoms)+"\n")
    top = rtl/"forest_top.sv"
    top_text = top.read_text()
    for i,a in enumerate(atoms):
        top_text = replace_unique(top_text,rf"^    assign selected_hit\[{i}\] = .+;$",
                                  f"    assign selected_hit[{i}] = event_accepted && ev_ch == 7'd{a['ch']};")
    outputs = {}
    for session, values in json.loads((fit/"correction-images.json").read_text()).items():
        target = image_dir/f"{session}.hex"
        text = target.read_text()
        words = []
        for addr, value in values.items():
            line = f"@{addr} 1{value}"
            pattern = rf"^@{addr} [0-9a-fA-F]+$"
            if re.search(pattern,text,re.MULTILINE) is not None:
                text = replace_unique(text,pattern,line)
            else:
                words.append(line)
        outputs[target] = text.rstrip("\n")+"\n"+("\n".join(words)+"\n" if words else "")
    if not outputs:
        raise ValueError("Correction installer received no session images")
    for file, text in ((path,observer_text),(event,event_text),(top,top_text),*outputs.items()):
        file.write_text(text)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit",type=Path,required=True)
    parser.add_argument("--rtl",type=Path,required=True)
    parser.add_argument("--images",type=Path,required=True)
    args=parser.parse_args()
    emit(args.fit,args.rtl,args.images)
