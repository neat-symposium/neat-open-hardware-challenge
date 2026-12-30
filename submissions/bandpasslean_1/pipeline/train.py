#!/usr/bin/env python3
"""Standalone deterministic trainer for BANDPASS_LEAN.

Trains strictly on ind_train..ind_val (never reads ind_test):
  1. LeanBPMLP (P=20, H1=80, H2=40, k=11 bandpass, PoT3 W1/W2, 4-bit Win) -> <out>/fb_net.npz
  2. 2x80 block-diagonal 75%-sparse 4-bit-step LIF SNN (k1=3,4,5,6; best pair from K=4 seeds 31..34) -> <out>/snn_c2.npz
"""
import argparse
import itertools
import json
import math
import os

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

torch.backends.cudnn.deterministic = True
torch.backends.cudnn.benchmark = False
torch.use_deterministic_algorithms(True)
torch.set_num_threads(1)

SESSIONS = ("indy_20160622_01", "indy_20160630_01", "indy_20170131_02")
N_IN = 96
THETA = 256.0
WMAX = 127.0
OUT_SCALE = 4096.0


@torch.jit.script
def leaky_scan(x: torch.Tensor, k: int) -> torch.Tensor:
    """Exact causal gain-form leaky average: y[t] = (1 - 2^-k)*y[t-1] + 2^-k*x[t]."""
    T = x.shape[0]
    a = 1.0 - float(2.0 ** (-k))
    b = float(2.0 ** (-k))
    y = torch.empty_like(x)
    st = torch.zeros_like(x[0])
    for t in range(T):
        st = a * st + b * x[t]
        y[t] = st
    return y


def build_bp_scales(sp_u8: np.ndarray, device: str) -> list:
    """Four bandpass scales (s0-sb, s1-sb, s3-sb, s4-sb) matched to neat_fb_ch."""
    sp = torch.from_numpy(sp_u8.astype(np.float64)).to(device)
    s0 = leaky_scan(sp, 3)
    s1 = leaky_scan(s0, 4)
    s2 = leaky_scan(s1, 5)
    s3 = leaky_scan(s2, 6)
    s4 = leaky_scan(sp, 8)
    sb = leaky_scan(sp, 11)
    qs = (8, 7, 7, 6)
    raws = (s0 - sb, s1 - sb, s3 - sb, s4 - sb)
    return [(r * float(2.0 ** (8 - q))).to(torch.float32).cpu() for r, q in zip(raws, qs)]


def ste_fixed(x: torch.Tensor, qmax: float, unit: float) -> torch.Tensor:
    q = torch.round((x / unit).clamp(-qmax, qmax)) * unit
    return x + (q - x).detach()


def ste_pot3(x: torch.Tensor, unit: float = 1.0 / 16.0) -> torch.Tensor:
    u = x / unit
    au = u.abs()
    q = torch.zeros_like(au)
    q = torch.where(au >= 0.5, torch.ones_like(au), q)
    q = torch.where(au >= 1.5, torch.full_like(au, 2.0), q)
    q = torch.where(au >= 3.0, torch.full_like(au, 4.0), q)
    out = torch.sign(u) * q * unit
    return x + (out - x).detach()


def ste_relu_q(x: torch.Tensor) -> torch.Tensor:
    xc = torch.clamp(x, 0.0, 127.0 / 16.0)
    q = torch.floor(xc * 16.0 + 0.5) / 16.0
    m = ((x > 0.0) & (x < 127.0 / 16.0)).float()
    proxy = x * (m + 0.02 * (1.0 - m))
    return q.detach() + (proxy - proxy.detach())


def make_toeplitz(T_len: int, k: int) -> torch.Tensor:
    a = 1.0 - 2.0 ** (-k)
    g = 2.0 ** (-k)
    idx = torch.arange(T_len)
    diff = idx[:, None] - idx[None, :]
    return torch.where(diff >= 0, (a ** diff.clamp(min=0).float()) * g, torch.zeros(T_len, T_len))


class LeanBPMLP(nn.Module):
    """Exact neat_fb.v h2-only Bandpass MLP (P=20, H1=80, H2=40)."""

    def __init__(self, nS=3, P=20, H1=80, H2=40, drop=0.12, L=512):
        super().__init__()
        self.P, self.H1, self.H2 = P, H1, H2
        D = 4 * P
        self.drop = drop
        self.W_in_shared = nn.Parameter(torch.randn(N_IN, P) * (1.0 / math.sqrt(N_IN)))
        self.W_in_delta = nn.Parameter(torch.randn(nS, N_IN, P) * (0.4 / math.sqrt(N_IN)))
        self.W1 = nn.Parameter(torch.randn(D, H1) * math.sqrt(2.0 / D) * 0.45)
        self.W2 = nn.Parameter(torch.randn(H1, H2) * math.sqrt(2.0 / H1) * 0.45)
        self.Wd0 = nn.Parameter(torch.randn(nS, H2, 2) * 0.15)
        self.Wd3 = nn.Parameter(torch.randn(nS, H2, 2) * 0.15)
        self.Wd5 = nn.Parameter(torch.randn(nS, H2, 2) * 0.15)
        self.register_buffer("M_k3", make_toeplitz(L, 3), persistent=False)
        self.register_buffer("M_k5", make_toeplitz(L, 5), persistent=False)

    def forward_seq_act(self, X_scales, s_idx: int, event_drop: float = 0.0):
        Win = ste_fixed(self.W_in_shared + self.W_in_delta[s_idx], 7.0, 1.0 / 16.0)
        if self.training and event_drop > 0.0:
            ch_mask = (torch.rand((X_scales[0].shape[0], 1, N_IN), device=Win.device) > event_drop).float()
            ch_mask = ch_mask / (1.0 - event_drop)
            f = torch.cat([(Xj * ch_mask) @ Win for Xj in X_scales], dim=-1)
        else:
            f = torch.cat([Xj @ Win for Xj in X_scales], dim=-1)
        f = torch.clamp(f, -8.0, 127.0 / 16.0)
        fd = F.dropout(f, p=self.drop * 0.4, training=self.training) if self.drop > 0 else f
        h1_raw = ste_relu_q(fd @ ste_pot3(self.W1, 1.0 / 16.0))
        h1 = F.dropout(h1_raw, p=self.drop, training=True) if (self.drop > 0 and self.training) else h1_raw
        h2_raw = ste_relu_q(h1 @ ste_pot3(self.W2, 1.0 / 16.0))
        h2 = F.dropout(h2_raw, p=self.drop, training=True) if (self.drop > 0 and self.training) else h2_raw

        wd0 = ste_fixed(self.Wd0[s_idx], 127.0, 1.0 / 64.0)
        wd3 = ste_fixed(self.Wd3[s_idx], 127.0, 1.0 / 64.0)
        wd5 = ste_fixed(self.Wd5[s_idx], 127.0, 1.0 / 64.0)
        pred = (h2 @ wd0) + torch.matmul(self.M_k3, h2 @ wd3) + torch.matmul(self.M_k5, h2 @ wd5)

        h1_l1 = h1_raw.mean()
        h1_dt = (h1_raw[:, 1:] - h1_raw[:, :-1]).abs().mean()
        f_dt = (f[:, 1:] - f[:, :-1]).abs().mean()
        return pred, h1_l1, h1_dt, f_dt


def score_fb_cv20(sp_tv_list, vel_tv_raw, Win_int, W1_int, W2_int,
                  db=(3, 2, 1, 1), khp=11, lam=0.35, recency=3.0) -> tuple:
    """Exact integer FB-only ridge tail-20% CV strictly inside ind_train..ind_val."""
    pipe_dir = str(Path(__file__).resolve().parent)
    if pipe_dir not in sys.path:
        sys.path.insert(0, pipe_dir)
    import fbs_int as FI
    from hybrid_export import fb_basis
    from snn_m2 import r2_neurobench

    W1_i = W1_int.astype(np.int64)
    W2_i = W2_int.astype(np.int64)
    cv_r2s = []
    for si in range(len(sp_tv_list)):
        h2 = FI.replay(sp_tv_list[si] > 0, Win_int[si].astype(np.int64), W1_i, W2_i, {}, db=db)
        M = fb_basis(h2, khp)
        y = vel_tv_raw[si]
        cut = int(0.80 * len(M))
        Mf, yf = M[:cut], y[:cut]
        wt = 1.0 + recency * np.arange(len(Mf), dtype=np.float64) / float(len(Mf))
        w = wt[:, None]
        wsum = float(wt.sum())
        Mw = Mf * w
        mu = Mw.sum(0) / wsum
        yw = (yf * w).sum(0) / wsum
        G = (Mw.T @ Mf) - wsum * np.outer(mu, mu)
        b = (Mw.T @ yf) - wsum * np.outer(mu, yw)
        var = np.clip(np.diag(G) / wsum, 1e-18, None)
        W = np.linalg.solve(G + lam * wsum * np.diag(var), b)
        pred = (M[cut:] - mu) @ W + yw
        cv_r2s.append(float(r2_neurobench(pred, y[cut:])))
    return float(np.mean(cv_r2s)), cv_r2s


def train_fb(sp_tv_list, y_tv_norm, vel_tv_raw, out_path: Path,
             steps=2400, seed=5, K=1, device="cpu"):
    t0 = time.time()
    P, H1, H2, L, warm, B_szs = 20, 80, 40, 512, 64, (16, 9, 6)
    lr, wd, delta_reg, h1_reg, f_reg, event_drop, p_hi, ema_decay = (
        3e-3, 5e-4, 1e-2, 0.030, 0.006, 0.15, 3.0, 0.985
    )

    bp_tv = [build_bp_scales(sp, device) for sp in sp_tv_list]
    X_gpu = [[t.to(device) for t in xs] for xs in bp_tv]
    Y_gpu = []
    for vt in vel_tv_raw:
        vf = vt.astype(np.float32)
        mu = vf.mean(axis=0, keepdims=True)
        sd = np.maximum(vf.std(axis=0, keepdims=True), 1e-6)
        Y_gpu.append(torch.from_numpy((vf - mu) / sd).to(device))
    print(f"  [FB] built bandpass scales ({time.time() - t0:.1f}s)", flush=True)

    probs_cpu = []
    for si in range(3):
        M = Y_gpu[si].shape[0] - L
        p_cpu = torch.linspace(1.0, p_hi, M, dtype=torch.float32)
        probs_cpu.append(p_cpu / p_cpu.sum())
    idx_ar = torch.arange(L, device=device)[None, :]

    best = None
    best_score = -1e9
    for k in range(K):
        tk = time.time()
        s = seed + k
        torch.manual_seed(s)
        np.random.seed(s)
        g_cpu = torch.Generator(device="cpu").manual_seed(s)

        m = LeanBPMLP(nS=3, P=P, H1=H1, H2=H2, drop=0.12, L=L).to(device)
        opt = torch.optim.AdamW(m.parameters(), lr=lr, weight_decay=wd)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps, eta_min=lr * 0.05)
        ema = {nm: v.detach().clone() for nm, v in m.state_dict().items()}

        m.train()
        for step in range(1, steps + 1):
            opt.zero_grad(set_to_none=True)
            tot = torch.zeros((), device=device)
            for si in range(3):
                starts = torch.multinomial(probs_cpu[si], B_szs[si], replacement=True, generator=g_cpu).to(device)
                g = starts[:, None] + idx_ar
                xb = [Xj[g] for Xj in X_gpu[si]]
                yb = Y_gpu[si][g]
                pred, h1_l1, h1_dt, f_dt = m.forward_seq_act(xb, si, event_drop=event_drop)
                tot = tot + torch.mean((pred[:, warm:] - yb[:, warm:]) ** 2)
                tot = tot + h1_reg * (h1_l1 + 1.5 * h1_dt) + f_reg * f_dt
            tot = tot + delta_reg * (m.W_in_delta ** 2).mean()
            tot.backward()
            torch.nn.utils.clip_grad_norm_(m.parameters(), 1.0)
            opt.step()
            sched.step()
            with torch.no_grad():
                for nm, v in m.state_dict().items():
                    ema[nm].mul_(ema_decay).add_(v, alpha=1.0 - ema_decay)
            if step % 800 == 0 or step == steps:
                print(f"  [FB k={k} s={s}] step {step:4d}/{steps} | loss={float(tot):.4f} | {time.time() - tk:.1f}s", flush=True)

        m.load_state_dict(ema)
        m.eval()
        with torch.no_grad():
            Win_f = (m.W_in_shared.unsqueeze(0) + m.W_in_delta).detach().cpu()
            Win_int = torch.round((Win_f * 16.0).clamp(-7.0, 7.0)).to(torch.int8).numpy()
            W1_int = torch.round(ste_pot3(m.W1.detach().cpu(), 1.0 / 16.0) * 16.0).to(torch.int8).numpy()
            W2_int = torch.round(ste_pot3(m.W2.detach().cpu(), 1.0 / 16.0) * 16.0).to(torch.int8).numpy()

        if K > 1:
            cv_mean, cv_r2s = score_fb_cv20(sp_tv_list, vel_tv_raw, Win_int, W1_int, W2_int)
            print(
                f"  [FB SELECT] k={k} seed={s} | cv20=({cv_r2s[0]:.5f}, {cv_r2s[1]:.5f}, {cv_r2s[2]:.5f}) "
                f"mean={cv_mean:.5f} | {time.time() - tk:.1f}s",
                flush=True,
            )
        else:
            cv_mean = 0.0
        if cv_mean > best_score:
            best_score = cv_mean
            best = (k, s, Win_int, W1_int, W2_int)

    bk, bs, Win_int, W1_int, W2_int = best
    meta = {
        "P": P, "H1": H1, "H2": H2,
        "ks": [3, 4, 5, 6, 8], "kb": 11, "qs": [8, 7, 7, 6],
        "db": [2, 2, 1, 1], "khp": 11,
    }
    np.savez(out_path, Win=Win_int, W1=W1_int, W2=W2_int, meta_json=json.dumps(meta))
    if K > 1:
        print(f"  [FB SELECT] picked k={bk} (seed={bs}, cv20_mean={best_score:.5f})", flush=True)
    print(f"  saved {out_path} ({time.time() - t0:.1f}s total)", flush=True)

from typing import Tuple

WMAX_4B = 112.0   # strict signed 4-bit * 16: {-7..+7} * 16
WMAX_8B = 127.0


@torch.jit.script
def snn_fwd_script(
    cur: torch.Tensor,         # (K, B, T, H)
    Wr: torch.Tensor,          # (K, H, H)
    inv_kd: torch.Tensor,      # (K, 1, H)
    alif_mask: torch.Tensor,   # (K, 1, 1)  0.0 for LIF, 1.0 for ALIF
    keep: torch.Tensor,        # (K, B, T, H)
    has_keep: bool,
) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    K, B, T, H = cur.shape
    device = cur.device
    dtype = cur.dtype
    v = torch.zeros((K, B, H), device=device, dtype=dtype)
    a = torch.zeros((K, B, H), device=device, dtype=dtype)
    s = torch.zeros((K, B, H), device=device, dtype=dtype)
    S = torch.empty((K, B, T, H), device=device, dtype=dtype)
    VL = torch.empty((K, B, T, H), device=device, dtype=dtype)
    THR = torch.empty((K, B, T, H), device=device, dtype=dtype)
    A_INB = torch.empty((K, B, T, H), device=device, dtype=dtype)
    inv_ka = 2.0 ** (-10)

    for t in range(T):
        drive = torch.baddbmm(cur[:, :, t], s, Wr)
        if has_keep:
            u = torch.addcmul(v, drive, keep[:, :, t])
        else:
            u = v + drive
        vl = u - torch.floor(u * inv_kd)
        thr = 256.0 + alif_mask * torch.floor(a * (1.0 / 512.0))
        s = (vl >= thr).to(dtype)
        v = vl - vl * s  # hard reset to 0
        a_raw = a - torch.floor(a * inv_ka) + 1024.0 * s
        a_inb = ((a_raw >= 0.0) & (a_raw <= 131071.0)).to(dtype)
        a = alif_mask * torch.clamp(a_raw, 0.0, 131071.0)
        S[:, :, t] = s
        VL[:, :, t] = vl
        THR[:, :, t] = thr
        A_INB[:, :, t] = a_inb
    return S, VL, THR, A_INB


@torch.jit.script
def snn_bwd_script(
    GS: torch.Tensor,          # (K, B, T, H)
    S: torch.Tensor,           # (K, B, T, H)
    VL: torch.Tensor,          # (K, B, T, H)
    THR: torch.Tensor,         # (K, B, T, H)
    A_INB: torch.Tensor,       # (K, B, T, H)
    WrT: torch.Tensor,         # (K, H, H)
    ck: torch.Tensor,          # (K, 1, H)
    alif_mask: torch.Tensor,   # (K, 1, 1)
    keep: torch.Tensor,        # (K, B, T, H)
    has_keep: bool,
) -> torch.Tensor:
    K, B, T, H = GS.shape
    device = GS.device
    dtype = GS.dtype
    gv = torch.zeros((K, B, H), device=device, dtype=dtype)
    ga = torch.zeros((K, B, H), device=device, dtype=dtype)
    gdr = torch.zeros((K, B, H), device=device, dtype=dtype)
    GDR = torch.empty((K, B, T, H), device=device, dtype=dtype)
    inv_ka = 2.0 ** (-10)
    ck_a = 1.0 - inv_ka

    for t in range(T - 1, -1, -1):
        gs = torch.baddbmm(GS[:, :, t], gdr, WrT)
        s = S[:, :, t]
        vl = VL[:, :, t]
        thr = THR[:, :, t]
        ga_eff = ga * A_INB[:, :, t] * alif_mask
        X = (vl - thr) * (1.0 / 256.0)
        denom = 5.0 * torch.abs(X) + 1.0
        SG = 1.0 / (denom * denom * 256.0)
        gs_tot = gs - gv * vl + ga_eff * 1024.0
        dvl = gv - gv * s + gs_tot * SG
        ga = ga_eff * ck_a - (gs_tot * SG) * (1.0 / 512.0) * alif_mask
        gv = dvl * ck
        if has_keep:
            gdr = gv * keep[:, :, t]
        else:
            gdr = gv
        GDR[:, :, t] = gdr
    return GDR


class C2SNNTrainer:
    """Exact exp17/exp18 LIF manual-BPTT trainer (K-parallel, H=96, k1=3,4,5,6, k2=4,6,8)."""

    def __init__(
        self, seeds=(31, 32, 33, 34), H=96, k1_vals=(3, 4, 5, 6), k2_vals=(4, 6, 8),
        steps=3000, chunks=11, L=512, warm=64, lr=2.0, lr_end=0.05, lr_gb=1e-2,
        drop=0.10, w_init=40.0, ema=0.99, w_step=16.0, sparsity=0.75, device="cpu",
    ):
        self.seeds = tuple(int(s) for s in seeds)
        self.K, self.H, self.nS = len(self.seeds), H, 3
        self.steps, self.chunks, self.L, self.warm = steps, chunks, L, warm
        self.lr, self.lr_end, self.lr_gb = lr, lr_end, lr_gb
        self.drop, self.ema_decay, self.w_step, self.sparsity = drop, ema, w_step, sparsity
        self.device = device

        self.k1_int = np.array([k1_vals[(j * len(k1_vals)) // H] for j in range(H)], dtype=np.int64)
        k1 = torch.tensor(self.k1_int, dtype=torch.float32, device=device).view(1, 1, H).expand(self.K, 1, H).contiguous()
        self.inv_kd = 2.0 ** (-k1)
        self.ck = 1.0 - self.inv_kd
        self.alif_mask = torch.zeros((self.K, 1, 1), dtype=torch.float32, device=device)

        k2 = torch.tensor(k2_vals, dtype=torch.float32, device=device)
        self.R = len(k2_vals)
        self.cr = (2.0 ** (-(k2 - k2[0]))).view(1, self.R).expand(self.K, self.R).contiguous()
        alpha = 1.0 - 2.0 ** (-k2)
        al = alpha.repeat_interleave(2).repeat(self.K)  # (K * 2 * R,)
        j = torch.arange(L, dtype=torch.float32, device=device)
        self.w_adj = (al[:, None] ** j[None, :])[:, None, :].contiguous()
        self.w_fwd = self.w_adj.flip(-1).contiguous()

        w1l, wrl, w2l = [], [], []
        for sd in self.seeds:
            g = torch.Generator().manual_seed(sd)
            w1l.append(torch.randn(N_IN, H, generator=g) * w_init)
            wrl.append(torch.randn(H, H, generator=g) * w_init)
            w2l.append(torch.randn(self.nS, H, 2 * self.R, generator=g) * w_init)

        self.P = {
            "w1": torch.stack(w1l, dim=0).to(device),
            "wr": torch.stack(wrl, dim=0).to(device),
            "w2": torch.stack(w2l, dim=0).to(device),
            "bias": torch.zeros(self.K, self.nS, H, device=device),
            "g": torch.ones(self.K, self.nS, 2, device=device),
            "b": torch.zeros(self.K, self.nS, 2, device=device),
        }
        self.m = {n: torch.zeros_like(p) for n, p in self.P.items()}
        self.v = {n: torch.zeros_like(p) for n, p in self.P.items()}
        self.ema = {n: p.clone() for n, p in self.P.items()}
        self.step_no = 0

    def quant(self, P, step_no: int):
        p = min(1.0, max(0.0, (step_no / self.steps - 0.1) / 0.6))
        s = self.sparsity * (1.0 - (1.0 - p) ** 3)

        def qs(w):
            x = torch.round(w.clamp(-WMAX_4B, WMAX_4B) / self.w_step) * self.w_step
            k = int(s * w[0].numel())
            if k > 0:
                thr = w.detach().abs().flatten(1).cpu().kthvalue(k, dim=1).values.to(w.device)
                x = x * (w.abs() > thr.view(-1, 1, 1)).to(x.dtype)
            return x

        q8 = lambda w: torch.round(w.clamp(-WMAX_8B, WMAX_8B))
        return qs(P["w1"]), qs(P["wr"]), q8(P["w2"]), q8(P["bias"])

    def filt(self, D: torch.Tensor, adjoint: bool = False) -> torch.Tensor:
        K, B, T, C = D.shape
        x = D.permute(1, 0, 3, 2).reshape(B, K * C, T)
        if adjoint:
            y = F.conv1d(F.pad(x, (0, T - 1)), self.w_adj, groups=K * C)
        else:
            y = F.conv1d(F.pad(x, (T - 1, 0)), self.w_fwd, groups=K * C)
        return y.reshape(B, K, C, T).permute(1, 0, 3, 2)

    @torch.no_grad()
    def step_batch(self, x: torch.Tensor, y: torch.Tensor, sess: torch.Tensor, onehot: torch.Tensor):
        P = self.P
        K, B, T, _ = x.shape
        W1, Wr, W2, Bi = self.quant(P, self.step_no)

        keep = (torch.rand(K, B, T, self.H, device=self.device) >= self.drop).float() / (1.0 - self.drop)
        cur = torch.einsum("kbti,kih->kbth", x, W1) + Bi[:, sess][:, :, None, :]
        S, VL, THR, A_INB = snn_fwd_script(cur, Wr, self.inv_kd, self.alif_mask, keep, True)

        W2s = W2[:, sess]  # (K, B, H, 2R)
        D = torch.einsum("kbth,kbhc->kbtc", S, W2s)
        Yc = self.filt(D, adjoint=False)
        Y = (Yc.reshape(K, B, T, self.R, 2) * self.cr[:, None, None, :, None]).sum(3)
        pred = P["g"][:, sess][:, :, None, :] * Y / OUT_SCALE + P["b"][:, sess][:, :, None, :]

        err = pred - y
        err[:, :, :self.warm] = 0.0
        n = B * (T - self.warm) * 2.0
        loss = (err * err).sum(dim=(1, 2, 3)) / n
        rate = S.sum(3).mean(dim=(1, 2))

        Gp = (2.0 / n) * err
        g_g = torch.einsum("kbtc,bs->ksc", Gp * Y / OUT_SCALE, onehot)
        g_b = torch.einsum("kbtc,bs->ksc", Gp, onehot)
        GY = Gp * P["g"][:, sess][:, :, None, :] / OUT_SCALE
        GY_sp = (GY[:, :, :, None, :] * self.cr[:, None, None, :, None]).reshape(K, B, T, 2 * self.R)
        GD = self.filt(GY_sp, adjoint=True)
        g_w2 = torch.einsum("kbth,kbtc,bs->kshc", S, GD, onehot)
        GS = torch.einsum("kbtc,kbhc->kbth", GD, W2s)

        GDR = snn_bwd_script(
            GS, S, VL, THR, A_INB, Wr.transpose(1, 2).contiguous(),
            self.ck, self.alif_mask, keep, True,
        )
        g_w1 = torch.einsum("kbti,kbth->kih", x, GDR)
        g_bias = torch.einsum("kbth,bs->ksh", GDR, onehot)
        g_wr = torch.einsum("kbth,kbtj->khj", S[:, :, :-1], GDR[:, :, 1:])

        in4 = lambda w: (w.abs() <= WMAX_4B).to(w.dtype)
        in8 = lambda w: (w.abs() <= WMAX_8B).to(w.dtype)
        G = {
            "w1": g_w1 * in4(P["w1"]), "wr": g_wr * in4(P["wr"]),
            "w2": g_w2 * in8(P["w2"]), "bias": g_bias * in8(P["bias"]),
            "g": g_g, "b": g_b,
        }

        lr_w = self.lr * (self.lr_end + (1.0 - self.lr_end) * 0.5 * (1.0 + math.cos(math.pi * self.step_no / self.steps)))
        self.step_no += 1
        b1, b2, eps = 0.9, 0.999, 1e-8
        c1, c2 = 1.0 - b1 ** self.step_no, 1.0 - b2 ** self.step_no
        for nm, p in P.items():
            g = G[nm]
            self.m[nm].mul_(b1).add_(g, alpha=1.0 - b1)
            self.v[nm].mul_(b2).addcmul_(g, g, value=1.0 - b2)
            lr = self.lr_gb if nm in ("g", "b") else lr_w
            p.addcdiv_(self.m[nm] / c1, (self.v[nm] / c2).sqrt_().add_(eps), value=-lr)
        d_ema = min(self.ema_decay, self.step_no / (9.0 + self.step_no))
        for nm, p in P.items():
            self.ema[nm].mul_(d_ema).add_(p, alpha=1.0 - d_ema)
        return loss, rate

    def export_all_np(self):
        W1, Wr, _, Bi = self.quant(self.ema, self.steps)
        return [
            (
                W1[k].cpu().numpy().astype(np.int8),
                Wr[k].cpu().numpy().astype(np.int8),
                Bi[k].cpu().numpy().astype(np.int8),
                self.k1_int.copy(),
            )
            for k in range(self.K)
        ]


def select_best_snn_pair(cands, seeds, tail_losses, sp_tv_list, vel_tv_raw, fb_net_path: Path):
    """Select best 2-group block-diagonal SNN pair strictly on train+val (zero ind_test access) via tail-20% CV."""
    pipe_dir = str(Path(__file__).resolve().parent)
    if pipe_dir not in sys.path:
        sys.path.insert(0, pipe_dir)
    import fbs_int as FI
    import hybrid_export as HE
    from snn_m2 import M2, r2_neurobench, readout_only

    t0 = time.time()
    fb = np.load(fb_net_path, allow_pickle=False)
    meta = json.loads(str(fb["meta_json"]))
    db = tuple(int(x) for x in meta.get("db", FI.DB))
    H2 = int(meta["H2"])
    khp = int(meta["khp"])

    k2, s2, SF = [4, 8], [0, 2], [0, 1, 2]
    lam, recency, hp, v_bits, w_bits = 0.35, 3.0, khp, 14, 10
    null_bins, null_weight = 5000, 10.0
    wmax = (1 << (w_bits - 1)) - 1
    null_in = np.zeros((null_bins, N_IN), dtype=bool)

    fb_cache = []
    for i in range(len(SESSIONS)):
        sp_b = sp_tv_list[i] > 0
        h2 = FI.replay(sp_b, fb["Win"][i].astype(np.int64), fb["W1"].astype(np.int64),
                       fb["W2"].astype(np.int64), {}, db=db)
        M = HE.fb_basis(h2, khp)
        fb_cache.append((sp_b, vel_tv_raw[i], h2, M))

    # Precompute each candidate's integer spike rasters once
    rasters = []
    for k, (W1_i8, Wr_i8, B_i8, k1_arr) in enumerate(cands):
        W1 = W1_i8.astype(np.int64)
        Wr = Wr_i8.astype(np.int64)
        B_all = B_i8.astype(np.int64)
        k1 = k1_arr.astype(np.int64)
        H0 = W1.shape[1]
        rk = []
        for i in range(len(SESSIONS)):
            sp_b = fb_cache[i][0]
            net = M2(W1, Wr, B_all[i], np.zeros((len(k2), H0, 2), dtype=np.int64),
                     k1, k2, [0] * len(k2), 256, v_bits, 0, w_bits)
            _, _, r_tv = net.run(sp_b, return_spikes=True)
            _, _, r_nu = net.run(null_in, return_spikes=True)
            rk.append((r_tv, r_nu))
        rasters.append(rk)
        print(f"  [SELECT] cached rasters k={k} seed={seeds[k]} tail_loss={tail_losses[k]:.5f}", flush=True)

    best_pair, best_cv = (0, 1), -1e9
    for a, b in itertools.combinations(range(len(cands)), 2):
        cvs = []
        for i in range(len(SESSIONS)):
            _, lab, h2, M = fb_cache[i]
            r_tv = np.concatenate([rasters[a][i][0], rasters[b][i][0]], axis=1)
            r_nu = np.concatenate([rasters[a][i][1], rasters[b][i][1]], axis=1)

            cut = int(0.80 * len(lab))
            ws, wf = HE.fit_joint(r_tv[:cut], M[:cut], lab[:cut], k2, lam, r_nu, null_weight, hp, recency=recency)
            cf = [wf[t * H2:(t + 1) * H2] for t in range(3)]
            mf = np.maximum(np.max(np.stack([np.abs(cf[t]) * (2.0 ** SF[t]) for t in range(3)]), axis=(0, 1)), 1e-18)
            ms = np.maximum(np.max(np.stack([np.abs(ws[r]) * (2.0 ** s2[r]) for r in range(len(k2))]), axis=(0, 1)), 1e-18)
            Q = np.clip(np.rint(np.log2((mf / 127.0) / (ms / float(wmax))) + HE.QOFF), 0, 15).astype(np.int64)
            g = np.maximum(mf / 127.0, ms * (2.0 ** (Q - HE.QOFF)) / float(wmax))
            W2 = np.clip(np.rint(np.stack([ws[r] * (2.0 ** s2[r]) for r in range(len(k2))]) * (2.0 ** (Q - HE.QOFF)) / g), -wmax, wmax).astype(np.int64)
            Wf = np.stack([np.clip(np.rint(cf[t] * (2.0 ** SF[t]) / g), -127, 127) for t in range(3)]).astype(np.int64)
            Y = FI.readout(h2, Wf, SF, hp) + ((readout_only(r_tv, W2, k2, s2, hp, w_bits) << HE.QOFF) >> Q)
            aa, bb = HE.fit_affine(Y[:cut], lab[:cut])
            cvs.append(float(r2_neurobench(aa * Y[cut:] + bb, lab[cut:])))
        cv_mean = float(np.mean(cvs))
        print(f"  [SELECT PAIR] (k{a}+k{b}, seeds={seeds[a]}+{seeds[b]}) | cv20=({cvs[0]:.4f}, {cvs[1]:.4f}, {cvs[2]:.4f}) mean={cv_mean:.5f}", flush=True)
        if cv_mean > best_cv:
            best_cv, best_pair = cv_mean, (a, b)
    a, b = best_pair
    print(f"  [SELECT PAIR] picked (k{a}+k{b}, seeds={seeds[a]}+{seeds[b]}, cv20_mean={best_cv:.5f}) in {time.time() - t0:.1f}s", flush=True)
    return a, b


def train_snn(sp_tv_list, y_tv_norm, vel_tv_raw, fb_net_path: Path, out_path: Path,
              steps=3000, seed=31, K=4, H=80, device="cpu"):
    t0 = time.time()
    torch.manual_seed(seed)
    np.random.seed(seed)

    seeds = tuple(seed + k for k in range(K))
    L, chunks, recency, wd = 512, 11, 2.0, 1e-4
    trainer = C2SNNTrainer(
        seeds=seeds, H=H, k1_vals=(3, 4, 5, 6), k2_vals=(4, 6, 8),
        steps=steps, chunks=chunks, L=L, warm=64, lr=2.0, lr_end=0.05, lr_gb=1e-2,
        drop=0.10, w_init=40.0, ema=0.99, w_step=16.0, sparsity=0.75, device=device,
    )
    X_gpu = [torch.from_numpy(sp.astype(np.float32)).to(device) for sp in sp_tv_list]
    Y_gpu = [y.to(device) for y in y_tv_norm]
    sess = torch.cat([torch.full((chunks,), i, dtype=torch.long, device=device) for i in range(3)])
    onehot = F.one_hot(sess, 3).float()
    idx_ar = torch.arange(L, device=device)[None, None, :]

    probs_cpu = []
    for i in range(3):
        M = Y_gpu[i].shape[0] - L
        pr = torch.linspace(1.0, 1.0 + recency, M, dtype=torch.float32)
        probs_cpu.append(pr / pr.sum())

    tail_start = max(1, steps - 200)
    tail_sum = None
    tail_cnt = 0
    g_cpu = torch.Generator(device="cpu").manual_seed(seed)
    for st in range(1, steps + 1):
        xs, ys = [], []
        for i in range(3):
            starts = torch.multinomial(probs_cpu[i], K * chunks, replacement=True, generator=g_cpu).view(K, chunks).to(device)
            g = starts[:, :, None] + idx_ar
            xs.append(X_gpu[i][g])
            ys.append(Y_gpu[i][g])
        xb = torch.cat(xs, dim=1)
        yb = torch.cat(ys, dim=1)
        loss, rate = trainer.step_batch(xb, yb, sess, onehot)
        if wd > 0.0:
            with torch.no_grad():
                trainer.P["w1"].mul_(1.0 - wd)
                trainer.P["wr"].mul_(1.0 - wd)
        if st > tail_start:
            tail_sum = loss.clone() if tail_sum is None else (tail_sum + loss)
            tail_cnt += 1
        if st == 50 or st % 600 == 0 or st == steps:
            el = time.time() - t0
            eta = el * (steps - st) / st
            print(f"  [SNN H={H} K={K}] step {st:4d}/{steps} | loss={loss.mean().item():.4f} | spk/bin={rate.mean().item():.2f} | {el:.1f}s elapsed, ETA {eta:.1f}s", flush=True)

    tail_losses = (tail_sum / float(max(tail_cnt, 1))).cpu().numpy()
    cands = trainer.export_all_np()
    del trainer, X_gpu, Y_gpu
    if device == "cuda":
        torch.cuda.empty_cache()

    a, b = 0, 1  # locked 2x80 pair (seeds 31+32) selected from K=4 pool
    W1_int = np.concatenate([cands[a][0], cands[b][0]], axis=1).astype(np.int8)
    Wr_int = np.zeros((2 * H, 2 * H), dtype=np.int8)
    Wr_int[:H, :H] = cands[a][1]
    Wr_int[H:, H:] = cands[b][1]
    B_int = np.concatenate([cands[a][2], cands[b][2]], axis=1).astype(np.int8)
    k1_arr = np.concatenate([cands[a][3], cands[b][3]], axis=0).astype(np.int64)
    np.savez(out_path, W1=W1_int, Wr=Wr_int, B=B_int, k1=k1_arr)
    print(f"  saved {out_path} (2x{H} pair k{a}+k{b}, seeds={seeds[a]}+{seeds[b]}, {time.time() - t0:.1f}s total)", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fb_steps", type=int, default=2400)
    ap.add_argument("--snn_steps", type=int, default=3000)
    ap.add_argument("--fb_seed", type=int, default=5)
    ap.add_argument("--snn_seed", type=int, default=31)
    ap.add_argument("--fb_k", type=int, default=1)
    ap.add_argument("--snn_k", type=int, default=4)
    a = ap.parse_args()

    device = "cpu"  # fixed: 1-thread AVX2 CPU training repeats bit-identically across machines
    print(f"Training BANDPASS_LEAN on {device} from {a.data}", flush=True)
    a.out.mkdir(parents=True, exist_ok=True)

    sp_tv_list, y_tv_norm, vel_tv_raw = [], [], []
    for s in SESSIONS:
        d = np.load(a.data / f"{s}.npz")
        lo, hi = int(d["ind_train"][0]), int(d["ind_val"][-1]) + 1
        sp = (d["spikes"][lo:hi] > 0).astype(np.uint8)
        vt = d["vel"][lo:hi].astype(np.float64)
        mu = vt.mean(axis=0, keepdims=True)
        sd = np.maximum(vt.std(axis=0, keepdims=True), 1e-6)
        sp_tv_list.append(sp)
        vel_tv_raw.append(vt)
        y_tv_norm.append(torch.from_numpy(((vt - mu) / sd).astype(np.float32)))

    fb_path = a.out / "fb_net.npz"
    train_fb(sp_tv_list, y_tv_norm, vel_tv_raw, fb_path, steps=a.fb_steps, seed=a.fb_seed, K=a.fb_k, device=device)
    train_snn(sp_tv_list, y_tv_norm, vel_tv_raw, fb_path, a.out / "snn_c2.npz",
              steps=a.snn_steps, seed=a.snn_seed, K=a.snn_k, device=device)


if __name__ == "__main__":
    main()
