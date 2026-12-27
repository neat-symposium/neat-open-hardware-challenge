#!/usr/bin/env python3
# Modified by team SendaiSpikes, December 2026, from masiha_1 (MASIHA, aminyld/MASIHA commit c5b35c09, Apache-2.0).
# See "What we changed" in README.md.
"""Train the hidden layer of the decoder (first half of the pipeline's train step).

K recurrent spiking networks (members, one per seed) are trained side by side on one CPU thread, with
backpropagation through time written out by hand (no autograd); the result is deterministic.
Each member has H leaky integrate-and-fire neurons with input weights W1 (96 x H), recurrent weights Wr (H x H) and
leak shifts K1 (one value per equal part of the member), shared by the sessions, and per session a bias row and a
read-out: R leaky integrators per axis with weights W2, then a gain and an offset per axis.
The forward pass uses integer weights in [-127, 127] (rounded to multiples of --w_step, a share --sparsity of the hidden
weights set to zero, by default by one ranking over W1 and Wr of a member, with a straight-through gradient) and the circuit's
leak with its floor; the spike has a fast-sigmoid surrogate gradient. It differs from the circuit in two points: the
membrane is not saturated, and the read-out integrators are linear (o = a o + d, without the floor of the shift).
export.py keeps W1, Wr, K1 and the bias rows and fits a new read-out to the exact integer model of the circuit.

Training data: chunks of L bins drawn uniformly from the training and validation blocks of the three sessions (the
test block is not used). Loss: mean squared error of the normalised velocity, without the first `warm` bins of a
chunk. Dropout on the drive of each neuron and bin; Adam with a cosine decay of the learning rate; the result is an
exponential moving average of the weights.
Writes <out>/model.pt (weights, leak shifts, label normalisation) and <out>/result.json (options, training log, R² of
the float network on the validation block, which is part of the training data).
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
from snn_m2 import r2_neurobench  # noqa: E402

SESSIONS = ["indy_20160622_01", "indy_20160630_01", "indy_20170131_02"]
N_IN = 96            # input channels
THETA = 256          # firing threshold of the hidden neurons
WMAX = 127.0         # the weights are integers in [-WMAX, WMAX]
OUT_SCALE = 4096.0   # the sum of the read-out integrators is divided by this before the gain
LOG_EVERY = 100      # steps between two lines of the training log


def contiguous(ind):
    """A block given by its bin indices, as (first, end); the indices must be consecutive."""
    assert np.all(np.diff(ind) == 1)
    return int(ind[0]), int(ind[-1]) + 1


def parse():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True, help="folder with <session>.npz of the three sessions")
    ap.add_argument("--out", type=Path, required=True, help="output folder")
    ap.add_argument("--seeds", default="1,2", help="one seed per member")
    ap.add_argument("--H", type=int, default=128, help="neurons per member")
    ap.add_argument("--k1", default="4,5,6", help="leak shifts of the hidden neurons, one per equal part of a member")
    ap.add_argument("--k2", default="4,6,8", help="leak shifts of the read-out integrators")
    ap.add_argument("--steps", type=int, default=1500, help="training steps")
    ap.add_argument("--chunks", type=int, default=21, help="chunks per session in a step")
    ap.add_argument("--L", type=int, default=256, help="bins per chunk")
    ap.add_argument("--warm", type=int, default=64, help="first bins of a chunk that are not in the loss")
    ap.add_argument("--lr", type=float, default=2.0, help="learning rate of the weights")
    ap.add_argument("--lr_end", type=float, default=0.05, help="final learning rate, as a fraction of --lr")
    ap.add_argument("--drop", type=float, default=0.1, help="dropout probability of the drive of a neuron in a bin")
    ap.add_argument("--w_init", type=float, default=40.0, help="standard deviation of the initial weights")
    ap.add_argument("--ema", type=float, default=0.99, help="decay of the moving average of the weights")
    ap.add_argument("--w_step", type=float, default=1.0, help="the hidden weights are multiples of this (16: 4 bits)")
    ap.add_argument("--sparsity", type=float, default=0.0, help="share of the hidden weights of a matrix that is zero")
    ap.add_argument("--e_pen", type=float, default=0.0, help="weight of the hidden-spike energy (nJ per bin) in the loss")
    ap.add_argument("--e_spk", type=float, default=0.115, help="nJ of a hidden spike: its clock cycle and the read-out")
    ap.add_argument("--e_syn", type=float, default=0.0033, help="nJ of one membrane update that a spike causes")
    ap.add_argument("--e_ramp", type=float, default=0.3, help="share of the steps over which --e_pen rises from 0")
    ap.add_argument("--rank", default="rate", choices=("rate", "matrix"),
                    help="zeros: one ranking per member weighted by row activity, or plain magnitude in every matrix")
    ap.add_argument("--rank_r0", type=float, default=0.02, help="row activity (per bin) at which a weight counts half")
    ap.add_argument("--ckpt", type=int, default=500, help="steps between two checkpoints in --out (resumed from)")
    return ap.parse_args()


class Trainer:
    """The K members side by side (the first dimension of every tensor), their Adam state and the moving average of
    their weights."""

    def __init__(self, a):
        seeds = [int(s) for s in a.seeds.split(",")]
        K, H, nS = len(seeds), a.H, len(SESSIONS)
        self.a, self.K, self.H, self.nS = a, K, H, nS
        k2 = [int(x) for x in a.k2.split(",")]
        self.k2 = torch.tensor([k2] * K, dtype=torch.float32)                # (K, R) leak shifts of the integrators
        self.R = self.k2.shape[1]
        self.alpha = 1.0 - 2.0 ** (-self.k2)                                  # (K, R) integrator factors
        self.cr = 2.0 ** (-(self.k2 - self.k2[:, :1]))                        # (K, R) weight of integrator r in Y
        k1 = [int(x) for x in a.k1.split(",")]
        self.k1 = torch.tensor([[k1[(j * len(k1)) // H] for j in range(H)]] * K, dtype=torch.float32)   # (K, H)
        self.inv_kd = 2.0 ** (-self.k1)                                       # (K, H)
        self.ck = 1.0 - self.inv_kd
        self.drop = torch.full((K, 1, 1, 1), a.drop)

        def init(seed):
            g = torch.Generator().manual_seed(seed)
            w1 = torch.randn(N_IN, H, generator=g) * a.w_init
            wr = torch.randn(H, H, generator=g) * a.w_init
            w2 = torch.randn(nS, H, 2 * self.R, generator=g) * a.w_init
            return w1, wr, w2
        w1, wr, w2 = zip(*[init(s) for s in seeds])
        self.P = {"w1": torch.stack(w1), "wr": torch.stack(wr), "w2": torch.stack(w2),
                  "bias": torch.zeros(K, nS, H), "g": torch.ones(K, nS, 2), "b": torch.zeros(K, nS, 2)}
        self.gen = torch.Generator().manual_seed(1000 + seeds[0])            # chunk positions and dropout masks
        # Adam state (two learning rates: the weights, and the read-out gain and offset)
        self.m = {n: torch.zeros_like(p) for n, p in self.P.items()}
        self.v = {n: torch.zeros_like(p) for n, p in self.P.items()}
        self.step_no = 0
        self.ema = {n: p.clone() for n, p in self.P.items()}
        self.r_in = None                                                      # (96,) events per bin of every channel
        self.r_h = torch.full((K, H), 0.05)                                   # running spikes per bin of every neuron

    def quant(self, P):
        """The weights as the circuit sees them: rounded to integers in [-WMAX, WMAX]."""
        q = lambda w: torch.round(w.clamp(-WMAX, WMAX))
        st = self.a.w_step
        # the smallest weights of a matrix are zero: their share rises from 0 (first tenth of the steps) to
        # --sparsity (after seven tenths), then stays
        p = min(1.0, max(0.0, (self.step_no / self.a.steps - 0.1) / 0.6))
        s = self.a.sparsity * (1.0 - (1.0 - p) ** 3)

        top = math.floor(WMAX / st) * st                                      # 120 on the grid of 8

        def grid(w):
            return torch.round(w.clamp(-top, top) / st) * st

        def cut(x, score):                                                    # zero the share s with the lowest score
            k = int(s * score[0].numel())
            if k == 0:
                return x
            thr = score.flatten(1).kthvalue(k, dim=1).values
            return x * (score > thr.view(-1, 1, 1)).to(x.dtype)
        w1, wr = P["w1"], P["wr"]
        if self.a.rank == "matrix":
            return cut(grid(w1), w1.abs()), cut(grid(wr), wr.abs()), q(P["w2"]), q(P["bias"])
        # A weight in a row of activity r moves its neuron by about w^2 r per bin and costs energy r + r0 (the update,
        # and the leakage of its gates): rank the weights of a member by the square root of that ratio, W1 and Wr together
        g = lambda r: torch.sqrt(r / (r + self.a.rank_r0))
        score = torch.cat([w1.abs() * g(self.r_in)[None, :, None], wr.abs() * g(self.r_h)[:, :, None]], 1)
        x = cut(torch.cat([grid(w1), grid(wr)], 1), score)
        return x[:, :N_IN], x[:, N_IN:], q(P["w2"]), q(P["bias"])

    def filt(self, D, adjoint=False):
        """Exponential filters along time of D (K, B, T, C), C = 2 R channels (integrator r, axis): causal
        o_t = sum_m a_r^m d_{t-m}, or the adjoint of that map."""
        K, B, T, C = D.shape
        j = torch.arange(T, device=D.device, dtype=D.dtype)
        al = self.alpha.to(D.dtype).repeat_interleave(2, dim=1).reshape(K * C, 1)        # per (member, channel)
        if adjoint:
            w = al ** j[None, :]                                               # w[j] = a^j, padded on the right
            pad = (0, T - 1)
        else:
            w = al ** (T - 1 - j)[None, :]                                     # w[j] = a^(T-1-j), padded on the left
            pad = (T - 1, 0)
        x = D.permute(1, 0, 3, 2).reshape(B, K * C, T)
        y = F.conv1d(F.pad(x, pad), w[:, None, :], groups=K * C)
        return y.reshape(B, K, C, T).permute(1, 0, 3, 2)

    def combine(self, Yc):
        """The output of a member from its integrators: (K, B, T, 2 R) -> (K, B, T, 2)."""
        K, B, T, C = Yc.shape
        return (Yc.reshape(K, B, T, self.R, 2) * self.cr.to(Yc.dtype)[:, None, None, :, None]).sum(3)

    def spread(self, GY):
        """The adjoint of combine: (K, B, T, 2) -> (K, B, T, 2 R)."""
        K, B, T, _ = GY.shape
        return (GY[:, :, :, None, :] * self.cr.to(GY.dtype)[:, None, None, :, None]).reshape(K, B, T, 2 * self.R)

    def forward(self, P, x, sess, train, keep=None):
        """x (K, B, T, 96) input events, sess (B,) session of each chunk, keep (K, B, T, H) dropout factors or None.
        Returns the prediction (K, B, T, 2), the spikes S (K, B, T, H), the membranes after the leak VL (K, B, T, H;
        only when train), the output of the integrators Y (K, B, T, 2) and the integer weights (W1, Wr, W2 of the
        chunks' sessions)."""
        W1, Wr, W2, Bi = self.quant(P)
        K, B, T, _ = x.shape
        cur = torch.einsum("kbti,kih->kbth", x, W1) + Bi[:, sess][:, :, None, :]
        v = torch.zeros(K, B, self.H, device=x.device)
        s = torch.zeros(K, B, self.H, device=x.device)
        inv_kd = self.inv_kd[:, None, :]
        Sl, VLl = [], []
        for t in range(T):
            drive = torch.baddbmm(cur[:, :, t], s, Wr)                         # the spikes of bin t-1 recur
            u = torch.addcmul(v, drive, keep[:, :, t]) if keep is not None else v + drive
            vl = u - torch.floor(u * inv_kd)                                   # leak: v - (v >> K1)
            s = (vl >= THETA).to(vl.dtype)
            v = vl - vl * s                                                    # reset of the neurons that fired
            Sl.append(s)
            if train:
                VLl.append(vl)
        S = torch.stack(Sl, 2)
        W2s = W2[:, sess]                                                      # (K, B, H, 2 R)
        D = torch.einsum("kbth,kbhc->kbtc", S, W2s)
        Y = self.combine(self.filt(D))
        pred = P["g"][:, sess][:, :, None, :] * Y / OUT_SCALE + P["b"][:, sess][:, :, None, :]
        return pred, S, (torch.stack(VLl, 2) if train else None), Y, (W1, Wr, W2s)

    def grads(self, x, y, sess):
        """One training batch: the loss and the hidden spikes per bin of each member, and the gradients of the latent
        weights (backpropagation through time)."""
        a, P = self.a, self.P
        K, B, T, _ = x.shape
        H, nS = self.H, self.nS
        keep = None
        if a.drop > 0:
            keep = (torch.rand(K, B, T, H, generator=self.gen) >= self.drop).to(x.dtype) / (1 - self.drop)
        pred, S, VL, Y, (W1, Wr, W2s) = self.forward(P, x, sess, True, keep)
        err = pred - y
        err[:, :, :a.warm] = 0
        n = B * (T - a.warm) * 2
        loss = (err ** 2).sum(dim=(1, 2, 3)) / n
        rate = S.sum(3).mean(dim=(1, 2))                                       # hidden spikes per bin, per member
        r_k = S.mean(dim=(1, 2))                                               # (K, H) spikes per bin of every neuron
        cost = a.e_spk + a.e_syn * (Wr != 0).sum(2).to(x.dtype)                # (K, H) nJ of one spike, by its fan-out
        lam = a.e_pen * min(1.0, self.step_no / max(1.0, a.e_ramp * a.steps))
        energy = (r_k * cost).sum(1)                                           # nJ per bin of the hidden spikes
        loss = loss + lam * energy
        Gp = 2.0 * err / n
        onehot = F.one_hot(sess, nS).to(x.dtype)                               # (B, nS)
        g_g = torch.einsum("kbtc,bs->ksc", Gp * Y / OUT_SCALE, onehot)
        g_b = torch.einsum("kbtc,bs->ksc", Gp, onehot)
        GY = Gp * P["g"][:, sess][:, :, None, :] / OUT_SCALE
        GD = self.filt(self.spread(GY), adjoint=True)
        g_w2 = torch.einsum("kbth,kbtc,bs->kshc", S, GD, onehot)
        GS = torch.einsum("kbtc,kbhc->kbth", GD, W2s)
        GS = GS + (lam / (B * T)) * cost[:, None, None, :]                     # every spike pays its own energy
        X = (VL - THETA) / THETA
        SG = 1.0 / ((5.0 * X.abs() + 1.0) ** 2 * THETA)                        # surrogate derivative of the spike
        ck = self.ck[:, None, :]
        gv = torch.zeros(K, B, H, device=x.device)
        gdr = torch.zeros(K, B, H, device=x.device)
        WrT = Wr.transpose(1, 2).contiguous()
        out = [None] * T
        for t in range(T - 1, -1, -1):
            gs = torch.baddbmm(GS[:, :, t], gdr, WrT)
            s, vl = S[:, :, t], VL[:, :, t]
            dvl = gv - gv * s + (gs - gv * vl) * SG[:, :, t]
            gv = dvl * ck
            gdr = gv * keep[:, :, t] if keep is not None else gv
            out[t] = gdr
        GDR = torch.stack(out, 2)                                              # dL/d drive (K, B, T, H)
        g_w1 = torch.einsum("kbti,kbth->kih", x, GDR)
        g_bias = torch.einsum("kbth,bs->ksh", GDR, onehot)
        g_wr = torch.einsum("kbth,kbtj->khj", S[:, :, :-1], GDR[:, :, 1:])
        # straight-through: a latent weight gets the gradient of its integer weight inside the clamp range
        inr = lambda w: (w.abs() <= WMAX).to(w.dtype)
        G = {"w1": g_w1 * inr(P["w1"]), "wr": g_wr * inr(P["wr"]), "w2": g_w2 * inr(P["w2"]),
             "bias": g_bias * inr(P["bias"]), "g": g_g, "b": g_b}
        self.r_h.mul_(0.99).add_(r_k, alpha=0.01)
        return loss, rate, energy, G

    def adam(self, G, lr_w, lr_gb=1e-2, b1=0.9, b2=0.999, eps=1e-8):
        self.step_no += 1
        c1, c2 = 1 - b1 ** self.step_no, 1 - b2 ** self.step_no
        for n, p in self.P.items():
            g = G[n]
            self.m[n].mul_(b1).add_(g, alpha=1 - b1)
            self.v[n].mul_(b2).addcmul_(g, g, value=1 - b2)
            lr = lr_gb if n in ("g", "b") else lr_w
            p.addcdiv_(self.m[n] / c1, (self.v[n] / c2).sqrt_().add_(eps), value=-lr)
        d = min(self.a.ema, self.step_no / (9 + self.step_no))
        for n, p in self.P.items():
            self.ema[n].mul_(d).add_(p, alpha=1 - d)


def main():
    a = parse()
    torch.use_deterministic_algorithms(True, warn_only=True)
    torch.set_num_threads(1)
    S = []
    for name in SESSIONS:
        d = np.load(a.data / f"{name}.npz")
        tr, va = contiguous(d["ind_train"]), contiguous(d["ind_val"])
        assert tr[1] == va[0], "the validation block must follow the training block"
        fit = (tr[0], va[1])                                                   # the training data
        X = d["spikes"][:va[1]].astype(np.float32)                             # the test block is not used
        V = d["vel"][:va[1]].astype(np.float32)
        mu = np.round(V[fit[0]:fit[1]].astype(np.float64).mean(0), 8).astype(np.float32)
        sd = np.round(V[fit[0]:fit[1]].astype(np.float64).std(0), 8).astype(np.float32)
        Vn = ((V - mu) / sd).astype(np.float32)
        S.append({"V": V, "mu": mu, "sd": sd, "fit": fit, "va": va,
                  "Xd": torch.from_numpy(X), "Yd": torch.from_numpy(Vn)})
    T_ = Trainer(a)
    T_.r_in = torch.from_numpy(np.mean([s["Xd"][s["fit"][0]:s["fit"][1]].numpy().astype(np.float64).mean(0) for s in S], 0)
                               .astype(np.float32))
    K, nS = T_.K, T_.nS

    def evaluate(P, chunk=4096, warm=256, group=64):
        """R² of the float network on the validation block of every session (K, nS), and its hidden spikes per bin.
        The block runs in chunks of `chunk` bins from the reset state, each after `warm` bins of the input before it,
        `group` chunks at a time."""
        out, rates = np.zeros((K, nS)), np.zeros((K, nS))
        for i, s in enumerate(S):
            lo, hi = s["va"]
            starts = list(range(lo, hi, chunk))
            full = np.zeros((K, hi - lo, 2))
            rate_sum, n_seq = np.zeros(K), 0
            per_call = max(1, group // K)
            for c0 in range(0, len(starts), per_call):
                st = starts[c0:c0 + per_call]
                idx = torch.arange(-warm, chunk)[None, :] + torch.tensor(st)[:, None]
                valid = (idx >= max(lo - warm, 0)) & (idx < hi)
                idx = idx.clamp(0, s["Xd"].shape[0] - 1)
                x = (s["Xd"][idx] * valid[..., None])[None].expand(K, -1, -1, -1)
                pred, Sp, _, _, _ = T_.forward(P, x, torch.full((len(st),), i, dtype=torch.long), False)
                pred = pred[:, :, warm:].numpy().astype(np.float64)
                for c, s0 in enumerate(st):
                    n = min(chunk, hi - s0)
                    full[:, s0 - lo:s0 - lo + n] = pred[:, c, :n]
                rate_sum += Sp.sum(3).mean(dim=(1, 2)).numpy() * len(st)
                n_seq += len(st)
            lab = s["V"][lo:hi].astype(np.float64)
            full = full * s["sd"] + s["mu"]
            for k in range(K):
                out[k, i] = r2_neurobench(full[k], lab)
            rates[:, i] = rate_sum / n_seq
        return out, rates

    hist = []
    t0 = time.time()
    a.out.mkdir(parents=True, exist_ok=True)
    state, first = a.out / "state.pt", 0
    if state.exists():                                                        # continue an interrupted run
        ck = torch.load(state, map_location="cpu", weights_only=True)
        T_.P, T_.m, T_.v, T_.ema, T_.r_h, T_.step_no = (ck[n] for n in ("P", "m", "v", "ema", "r_h", "step_no"))
        T_.gen.set_state(ck["rng"])
        hist, first = ck["hist"], ck["step_no"]
        t0 -= hist[-1]["t"] if hist else 0.0
    for step in range(first, a.steps):
        xs, ys, idx = [], [], []
        for i, s in enumerate(S):
            lo, hi = s["fit"]
            u = torch.rand(K, a.chunks, generator=T_.gen)
            starts = lo + (u * (hi - lo - a.L)).long()
            index = starts[:, :, None] + torch.arange(a.L)[None, None]
            xs.append(s["Xd"][index])
            ys.append(s["Yd"][index])
            idx.append(torch.full((a.chunks,), i, dtype=torch.long))
        x, y, sess = torch.cat(xs, 1), torch.cat(ys, 1), torch.cat(idx)
        loss, rate, energy, G = T_.grads(x, y, sess)
        lr = a.lr * (a.lr_end + (1 - a.lr_end) * 0.5 * (1 + math.cos(math.pi * step / a.steps)))
        T_.adam(G, lr)
        if (step + 1) % LOG_EVERY == 0 or step == a.steps - 1:
            rec = {"step": step + 1, "loss": loss.tolist(), "rate": rate.tolist(), "energy": energy.tolist(), "t": time.time() - t0}
            hist.append(rec)
            print(f"step {step + 1:5d} loss " + " ".join(f"{v:.3f}" for v in rec["loss"])
                  + " rate " + " ".join(f"{v:.2f}" for v in rec["rate"]) + f" ({time.time() - t0:.0f}s)", flush=True)
        if (step + 1) % a.ckpt == 0 and step + 1 < a.steps:
            torch.save({"P": T_.P, "m": T_.m, "v": T_.v, "ema": T_.ema, "r_h": T_.r_h, "step_no": T_.step_no,
                        "rng": T_.gen.get_state(), "hist": hist}, state)
    P = T_.ema
    args = {k: v for k, v in vars(a).items() if k != "out"}
    args["data"] = a.data.name
    res = {"args": args, "K": K, "hist": hist, "final": {}, "train_seconds": time.time() - t0}
    a.out.mkdir(parents=True, exist_ok=True)
    r, rates = evaluate(P)
    res["final"]["val"] = {"r2": r.tolist(), "mean": r.mean(1).tolist(), "spikes_per_bin": rates.tolist()}
    print("R² on the validation block (part of the training data): " + " ".join(f"{v:.4f}" for v in r.mean(1))
          + " | spikes per bin " + " ".join(f"{v:.2f}" for v in rates.mean(1)), flush=True)
    W1, Wr, W2, Bi = T_.quant(P)
    res["density"] = {"w1": [float((W1[k] != 0).float().mean()) for k in range(K)],
                      "wr": [float((Wr[k] != 0).float().mean()) for k in range(K)]}
    P = dict(P)
    P["w1"], P["wr"] = W1, Wr            # the weights as the circuit has them: multiples of --w_step, with the zeros
    torch.save({"params": P, "k1": T_.k1, "k2": T_.k2,
                "norm": [{"mu": torch.from_numpy(s["mu"]), "sd": torch.from_numpy(s["sd"])} for s in S]},
               a.out / "model.pt")
    with open(a.out / "result.json", "w") as f:
        json.dump(res, f, indent=1)
    print(f"saved {a.out} in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
