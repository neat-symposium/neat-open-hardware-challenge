"""Connect freshly trained native and forest stages to the correction pipeline."""

import argparse
import json
from pathlib import Path
import sys

import numpy as np

from correction_fit import SESSIONS

BANKS = ("mem_a", "mem_b", "e5", "adapter")
PARTS = ("train", "val")


def read(path):
    with np.load(path,allow_pickle=False) as data:
        return dict(data)


def states(out, core, upstream_code, core_code):
    """Write expanded adapter features, including the matched-validation control."""
    sys.path[:0] = [str(upstream_code), str(core_code)]
    import fit_joint as stock
    from joint_accelerator import configure

    out.mkdir(parents=True,exist_ok=False)
    configure(stock,out)
    for s in SESSIONS:
        group={p: read(core/f"{s}-{p}-states.npz") for p in PARTS}
        head={p: read(core/f"{s}-{p}-add_e5_adapter.npz") for p in PARTS}
        tr,va=group["train"],group["val"]
        n=int(.38*len(va["index"]))
        merged={name:np.concatenate((tr[name],va[name][:n])) for name in ("snn","fb",*BANKS)}
        truth=np.r_[head["train"]["truth"],head["val"]["truth"][:n]]
        fit,_=stock.fit_session(merged["snn"],merged["fb"],[merged[k] for k in BANKS],truth,len(tr["index"]))
        for p,block in group.items():
            index=block["index"]
            np.testing.assert_array_equal(index,head[p]["index"])
            decoded=head[p]["raw"]*head[p]["a"]+head[p]["b"]
            code=np.column_stack([block[k] for k in ("fb",*BANKS)])
            optional={}
            if p=="val":
                units=np.column_stack((block["fb"],*(block[k]<<stock.MEM_SHIFT for k in BANKS)))
                raw=stock.outputs(block["snn"],units,fit["W2"],fit["V"],fit["Q"])
                optional["paired"]=raw*fit["a"]+fit["b"]
            np.savez_compressed(out/f"{s}-{p}.npz",index=index,snn=block["snn"],state=code,
                                base=decoded,**optional)


def corrections(out, core, features, forest, teacher, forest_code):
    """Write exact native dots, selected forest output and teacher for correction fitting."""
    sys.path.insert(0,str(forest_code))
    from joint_leaves import dataset,inference,model

    out.mkdir(parents=True,exist_ok=False)
    config,trees=model(forest/"expert")
    choice=json.loads((forest/"joint/frozen.json").read_text())["selected"]["best_short"]
    tables=np.load(forest/"joint/best_short-leaves.npy",allow_pickle=False)
    for s in SESSIONS:
        fit=read(core/f"{s}-add_e5.npz")
        gain=np.asarray(choice["gains"][s],dtype=np.int64)
        for p in PARTS:
            native=read(core/f"{s}-{p}-states.npz")
            obs_teacher=read(teacher/f"{s}-observer-{p}.npz")
            memory=np.column_stack([native[k] for k in ("fb",*BANKS[:-1])]).astype(np.int16)
            memory[:,48:] <<= 1
            index=native["index"][::4]
            np.testing.assert_array_equal(index,obs_teacher["index"])
            limits=(0,48,160,256,368)
            source=np.column_stack([memory[:,a:b].astype(np.int32)@fit["V"][0,a:b].astype(np.int32)
                                    for a,b in zip(limits[:-1],limits[1:],strict=True)])
            record=dataset(features,s,p,config,trees)
            params={k:record["params"][k] for k in ("a","b","target_shift")}
            control,_=inference(record,tables,choice["budget"],gain)
            np.savez_compressed(out/f"{s}-{p}.npz",index=index,source=source,control=control,
                                regime=record["regime"],teacher=obs_teacher["teacher"],**params)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="stage",required=True)
    adapter=sub.add_parser("adapter")
    heads=sub.add_parser("corrections")
    for command in (adapter,heads):
        command.add_argument("--out",type=Path,required=True)
        command.add_argument("--core",type=Path,required=True)
    adapter.add_argument("--upstream-code",type=Path,required=True)
    adapter.add_argument("--core-code",type=Path,required=True)
    heads.add_argument("--features",type=Path,required=True)
    heads.add_argument("--forest",type=Path,required=True)
    heads.add_argument("--teacher",type=Path,required=True)
    heads.add_argument("--forest-code",type=Path,required=True)
    args=cli.parse_args()
    if args.stage=="adapter":
        states(args.out,args.core,args.upstream_code,args.core_code)
    else:
        corrections(args.out,args.core,args.features,args.forest,args.teacher,args.forest_code)
