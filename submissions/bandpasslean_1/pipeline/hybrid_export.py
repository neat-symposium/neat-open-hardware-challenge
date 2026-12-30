#!/usr/bin/env python3
"""Joint integer readout fit and export for BANDPASS_LEAN.

Reads raw trained models (<snn_c2.npz> and <fb_net.npz>), replays exact integer circuits on train+val
(and silent null bins), solves one ridge regression per session, quantizes to hardware bit widths
(8-bit FB readout V, 10-bit SNN readout W2, per-axis shift Q), checks register bounds, and writes:
  <out>/fb.npz
  <out>/<session>/model.npz
  <out>/hybrid.json
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fbs_int as FI  # noqa: E402
from snn_m2 import M2, feature_blocks, r2_neurobench, readout_only  # noqa: E402

SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")
QOFF = 2  # rtl/neat_decoder.v computes out_fb + ((out_snn << 2) >>> Q)


def leak(X: np.ndarray, a: float, b: float = 1.0) -> np.ndarray:
    F = np.empty_like(X, dtype=np.float64)
    st = np.zeros(X.shape[1], dtype=np.float64)
    for t in range(len(X)):
        st = a * st + b * X[t]
        F[t] = st
    return F


def fb_basis(h2: np.ndarray, khp: int) -> np.ndarray:
    h = np.ascontiguousarray(h2, dtype=np.float64)
    M = np.concatenate([h] + [leak(h, 1.0 - 2.0 ** -k) for k in FI.RK], axis=1)
    if khp > 0:
        M = M - leak(M, 1.0 - 2.0 ** -khp, 2.0 ** -khp)
    return M


def fit_joint(raster, M, labels, k2, lam, null_raster, null_weight, hp, recency=3.0):
    n, H = raster.shape
    Ps = H * len(k2)
    P = Ps + M.shape[1]
    s1 = np.zeros(P, dtype=np.float64)
    s2 = np.zeros((P, P), dtype=np.float64)
    sy = np.zeros((P, 2), dtype=np.float64)
    wt = 1.0 + recency * np.arange(n, dtype=np.float64) / float(n)
    for lo, F in feature_blocks(raster, k2, hp=hp):
        Z = np.concatenate([F, M[lo:lo + len(F)]], axis=1)
        w = wt[lo:lo + len(F), None]
        Zw = Z * w
        s1 += Zw.sum(0)
        s2 += Zw.T @ Z
        sy += Zw.T @ labels[lo:lo + len(F)]
    wsum = float(wt.sum())
    ysum = (labels * wt[:, None]).sum(0)
    ym = ysum / wsum
    n_eff = wsum
    if null_raster is not None and null_weight > 0.0:
        for lo, F in feature_blocks(null_raster, k2, hp=hp):
            s1[:Ps] += null_weight * F.sum(0)
            s2[:Ps, :Ps] += null_weight * (F.T @ F)
            sy[:Ps] += null_weight * np.outer(F.sum(0), ym)
        wsum += null_weight * len(null_raster)
        ysum = ysum + null_weight * len(null_raster) * ym
    mu = s1 / wsum
    yw = ysum / wsum
    G = s2 - wsum * np.outer(mu, mu)
    b = sy - wsum * np.outer(mu, yw)
    var = np.clip(np.diag(G) / wsum, 1e-18, None)
    W = np.linalg.solve(G + lam * n_eff * np.diag(var), b)
    return np.stack([W[r * H:(r + 1) * H] for r in range(len(k2))]), W[Ps:]


def fit_affine(Y: np.ndarray, lab: np.ndarray):
    Yf = np.asarray(Y, dtype=np.float64)
    a = np.zeros(2, dtype=np.float64)
    b = np.zeros(2, dtype=np.float64)
    for ax in range(2):
        ym = Yf[:, ax].mean()
        lm = lab[:, ax].mean()
        dy = Yf[:, ax] - ym
        denom = float(np.dot(dy, dy))
        a[ax] = float(np.dot(dy, lab[:, ax] - lm) / denom) if denom > 1e-18 else 0.0
        b[ax] = float(lm - a[ax] * ym)
    return a, b


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("snn_npz", type=Path)
    ap.add_argument("fb_net", type=Path)
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--k2", default="4,8")
    ap.add_argument("--s2", default="0,2")
    ap.add_argument("--fb_shifts", default="0,1,2")
    ap.add_argument("--lam", type=float, default=0.35)
    ap.add_argument("--recency", type=float, default=3.0)
    ap.add_argument("--hp", type=int, default=11)
    ap.add_argument("--v_bits", type=int, default=14)
    ap.add_argument("--w_bits", type=int, default=10)
    ap.add_argument("--null_bins", type=int, default=5000)
    ap.add_argument("--null_weight", type=float, default=10.0)
    a = ap.parse_args()

    snn = np.load(a.snn_npz, allow_pickle=False)
    W1 = snn["W1"].astype(np.int64)
    Wr = snn["Wr"].astype(np.int64)
    Bs = snn["B"].astype(np.int64)
    k1 = snn["k1"].astype(np.int64)
    H = W1.shape[1]

    fb = np.load(a.fb_net, allow_pickle=False)
    meta = json.loads(str(fb["meta_json"]))
    db = tuple(int(x) for x in meta.get("db", FI.DB))
    H2 = int(meta["H2"])
    khp = int(meta["khp"])
    assert khp == a.hp, f"FB khp={khp} must equal SNN hp={a.hp}"
    assert int(np.abs(fb["Win"]).max()) <= 7, "Win must fit in signed 4 bits (-7..7)"

    k2 = [int(x) for x in a.k2.split(",")]
    s2 = [int(x) for x in a.s2.split(",")]
    SF = [int(x) for x in a.fb_shifts.split(",")]
    assert len(k2) == len(s2) and len(SF) == 3

    wmax = (1 << (a.w_bits - 1)) - 1
    fbz = {
        "W1": fb["W1"].astype(np.int8),
        "W2": fb["W2"].astype(np.int8),
        "S": np.array(SF, dtype=np.int64),
        "meta_json": json.dumps(meta),
    }
    summary = {"meta": meta, "k2": k2, "s2": s2, "S": SF, "hp": a.hp,
               "v_bits": a.v_bits, "w_bits": a.w_bits, "sessions": {}}
    test_r2s = []

    for i, s in enumerate(SESSIONS):
        d = np.load(a.data / f"{s}.npz")
        lo, hi = int(d["ind_train"][0]), int(d["ind_val"][-1]) + 1
        sp = d["spikes"][lo:hi] > 0
        lab = d["vel"][lo:hi].astype(np.float64)

        net = M2(W1, Wr, Bs[i], np.zeros((len(k2), H, 2), dtype=np.int64),
                 k1, k2, [0] * len(k2), 256, a.v_bits, 0, a.w_bits)
        _, n_spk, raster = net.run(sp, return_spikes=True)
        _, _, null_raster = net.run(np.zeros((a.null_bins, 96), dtype=bool), return_spikes=True)

        st_fb = {}
        h2 = FI.replay(sp, fb["Win"][i].astype(np.int64), fb["W1"].astype(np.int64),
                       fb["W2"].astype(np.int64), st_fb, db=db)
        FI.check_widths(st_fb)
        M = fb_basis(h2, khp)

        ws, wf = fit_joint(raster, M, lab, k2, a.lam, null_raster, a.null_weight, a.hp, recency=a.recency)
        cf = [wf[t * H2:(t + 1) * H2] for t in range(3)]

        mf = np.max(np.stack([np.abs(cf[t]) * (2.0 ** SF[t]) for t in range(3)]), axis=(0, 1))
        ms = np.max(np.stack([np.abs(ws[r]) * (2.0 ** s2[r]) for r in range(len(k2))]), axis=(0, 1))
        mf = np.maximum(mf, 1e-18)
        ms = np.maximum(ms, 1e-18)

        q_ideal = np.log2((mf / 127.0) / (ms / float(wmax))) + QOFF
        Q = np.clip(np.rint(q_ideal), 0, 15).astype(np.int64)
        g = np.maximum(mf / 127.0, ms * (2.0 ** (Q - QOFF)) / float(wmax))

        W2 = np.clip(
            np.rint(np.stack([ws[r] * (2.0 ** s2[r]) for r in range(len(k2))]) * (2.0 ** (Q - QOFF)) / g),
            -wmax, wmax
        ).astype(np.int64)
        Wf = np.stack([
            np.clip(np.rint(cf[t] * (2.0 ** SF[t]) / g), -127, 127) for t in range(3)
        ]).astype(np.int64)

        st_ro = dict(st_fb)
        y_fb = FI.readout(h2, Wf, SF, khp, st_ro)
        FI.check_widths(st_ro)
        y_snn = readout_only(raster, W2, k2, s2, a.hp, a.w_bits)
        Y = y_fb + ((y_snn << QOFF) >> Q)
        aa, bb = fit_affine(Y, lab)

        sess_dir = a.out / s
        sess_dir.mkdir(parents=True, exist_ok=True)
        np.savez(
            sess_dir / "model.npz",
            W1=W1.astype(np.int8), Wr=Wr.astype(np.int8), B=Bs[i].astype(np.int8),
            W2=W2.astype(np.int16), k1=k1, k2=np.array(k2, dtype=np.int64),
            s2=np.array(s2, dtype=np.int64), hp=np.int64(a.hp),
            v_bits=np.int64(a.v_bits), w_bits=np.int64(a.w_bits),
            a=aa, b=bb, Q=Q,
        )
        fbz[f"{s}__Win"] = fb["Win"][i].astype(np.int8)
        fbz[f"{s}__V"] = Wf.astype(np.int8)
        fbz[f"{s}__Q"] = Q
        fbz[f"{s}__a"] = aa

        rs = {
            "Q": Q.tolist(), "q_ideal": np.round(q_ideal, 2).tolist(),
            "max_w2": int(np.abs(W2).max()), "max_wfb": int(np.abs(Wf).max()),
            "spk_per_bin": round(float(n_spk.mean()), 3), "fb_changed": st_fb["changed"],
            "r2_tv": round(float(r2_neurobench(aa * Y + bb, lab)), 5),
        }

        if "ind_test" in d.files:
            te = d["ind_test"]
            lt = d["vel"][te].astype(np.float64)
            if np.isfinite(lt).all() and float(lt.std()) > 1e-9:
                spt = d["spikes"][te] > 0
                ys, _ = M2(W1, Wr, Bs[i], W2, k1, k2, s2, 256, a.v_bits, a.hp, a.w_bits).run(spt)
                stt = {}
                h2t = FI.replay(spt, fb["Win"][i].astype(np.int64), fb["W1"].astype(np.int64),
                                fb["W2"].astype(np.int64), stt, db=db)
                FI.check_widths(stt)
                yf = FI.readout(h2t, Wf, SF, khp)
                r2t = float(r2_neurobench(aa * (yf + ((ys << QOFF) >> Q)) + bb, lt))
                rs["r2_test"] = round(r2t, 5)
                test_r2s.append(r2t)
                print(f"  {s}: Q={Q.tolist()} | tv_R2={rs['r2_tv']:.4f} | test_R2={r2t:.4f} | spk/bin={rs['spk_per_bin']}", flush=True)
            else:
                print(f"  {s}: Q={Q.tolist()} | tv_R2={rs['r2_tv']:.4f} | test labels blanked", flush=True)
        summary["sessions"][s] = rs

    a.out.mkdir(parents=True, exist_ok=True)
    np.savez(a.out / "fb.npz", **fbz)
    if test_r2s:
        summary["mean_r2_test"] = round(float(np.mean(test_r2s)), 5)
        print(f"Mean integer-model test R2: {summary['mean_r2_test']:.4f}", flush=True)
    (a.out / "hybrid.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Exported models -> {a.out}/fb.npz and <session>/model.npz", flush=True)


if __name__ == "__main__":
    main()
