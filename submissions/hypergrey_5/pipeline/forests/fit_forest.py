"""Rebuild the forest expert topology, integer leaves and fused RTL ROM offline."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import expert_forest
import forest_features
import forest_hardware
import joint_leaves


HERE = Path(__file__).resolve().parent


def build_library(source, out, cc):
    mac = sys.platform == "darwin"
    suffix = ".dylib" if mac else ".so"
    output = out / f"{source}{suffix}"
    flags = ["-dynamiclib"] if mac else ["-shared", "-fPIC"]
    cmd = [cc, "-O3", "-ffp-contract=off", "-std=c11", "-Wall", "-Wextra", *flags,
           str(HERE / f"{source}.c"), "-o", str(output)]
    subprocess.run(cmd, check=True)
    return output.resolve()


def run(data, out, cc, deploy_trees=None):
    scope = json.loads((data / "scope.json").read_text())
    if scope.get("splits") != ["train", "val"] or scope.get("sample_period_bins") != 4:
        raise ValueError("Expected masked train/validation features with a four-bin sampling period")
    if any(data.glob("*-test.npz")):
        raise ValueError("The fitting input contains a held-out archive")
    out.mkdir(parents=True, exist_ok=False)
    expert_forest.load_library(build_library("tree", out, cc))
    expert = out / "expert"
    expert_forest.fit(data, expert)
    joint = out / "joint"
    joint_leaves.fit(data, expert, joint, deploy_trees=deploy_trees)
    deployed = out / "model"
    recipe, forest = forest_hardware.prepare_model(expert, joint, "best_short", deployed)
    forest_hardware.emit(out / "rtl", True, deployed)
    forest_features.emit(out / "rtl", forest, recipe["budget"])
    print("Deployed forest", recipe["key"], recipe["gains"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--deploy-trees", type=int, choices=(16, 24, 32),
                        help="Select a masked fit at the required physical tree budget")
    args = parser.parse_args()
    run(args.features.resolve(), args.out.resolve(), args.cc, deploy_trees=args.deploy_trees)


if __name__ == "__main__":
    main()
