# MTL: a multi-timescale linear decoder for the NEAT Open Hardware Challenge

A small, multiplier-free decoder: the starter design's linear decoder, extended from one leaky integrator to a bank of
four (memories of about 16, 64, 256 and 1024 ms), with the weight registers behind a clock gate.

## The design

Per 4 ms bin, for each axis a ∈ {x, y} and each leak l ∈ {0..3} with K = (2, 4, 6, 8):

    acc[l,a] = Σ w[c,l,a] over the channels c active in the bin      (w: signed 8-bit, per session)
    s[l,a]   = s[l,a] − (s[l,a] >>> K[l]) + acc[l,a]                  (>>> rounds down)
    out[a]   = Σ_l (s[l,a] <<< e[l,a])                                (e: 4-bit power-of-two scale, per session)
    velocity = A·out + B                                              (read-out constants in submission.json)

Because each integrator is linear, this is exactly a ridge regression on the 96 × 4 leaky-integrated spike trains,
yet the circuit holds only 8 accumulators and 8 integrators: every event adds the channel's eight weights at once.

- **Configuration image** (`rtl/gen/<session>/neat_weights.hex`, 193 words): word 2c holds the four x weights of
  channel c (leak l in bits 8l+7:8l), word 2c+1 the four y weights, word 0xC0 the shifts (x leak l in bits 4l+3:4l,
  y in bits 16+4l+3:16+4l). `neat_config.vh` holds the four leaks and is identical for every session.
- **Power.** The 6 176 configuration flip-flops sit behind one `sky130_fd_sc_hd__dlclkp` clock gate that opens only
  while configuration words arrive, so they receive no clock during decoding. The clock runs one cycle per event and
  two per tick (`clk_req = tick | out_valid`), about 14 cycles per bin on average.
- **No overflow by construction.** |acc| < 2^14, |s[l]| < 2^(14+K), and the training caps each shift so that every
  term is below 2^28; the sum of four fits in the 32-bit outputs.
- **Empty stream.** Without events every integrator stays at zero, so the output is constant.

## Training (`pipeline/`)

`pipeline/run_pipeline.sh train <data_dir>` fits, per session, a ridge regression on the leaky-filtered spikes of
the training block (strength chosen on the validation block), quantises the weights to 8 bits with one power-of-two
scale per leak and axis, and refits A, B on the integer model. numpy only, single thread, no random numbers, a few
seconds per session. `generate <session>` writes `rtl/gen/<session>/` and the read-out constants.

## Results (local, Icarus Verilog 13.0)

Final fit on training + validation (strength chosen on validation from a training-only fit). All numbers from
`work/finish_phase1.sh` on the final weights; `evaluate/subm.py --check`: valid.

| session | test R² (starter) | RTL vs model | real time | empty-stream R² |
|---|---|---|---|---|
| indy_20160622_01 | 0.5915 (0.457) | BIT-EXACT, all 132 745 test bins | PASS | −0.001 |
| indy_20160630_01 | 0.3440 (0.316) | BIT-EXACT, all 107 444 test bins | PASS | −0.892 |
| indy_20170131_02 | 0.5544 (0.451) | BIT-EXACT, all 52 116 test bins | PASS | −0.036 |
| **mean** | **0.4966** (0.408) | | | |

Power was not measured locally (needs LibreLane and the SKY130 PDK); from the per-cell and per-cycle figures of the
evaluated entries we expect well under 2 µW.

## Credits and licence

Apache-2.0. Derived from the challenge's starter design (`submission_template/`, Apache-2.0): `pipeline/` and
`rtl/neat_decoder.v` were rewritten for the filter bank; `rtl/neat_clkgate.v` is copied unchanged from the eligible
entry `masiha_1` (Apache-2.0), as RULES.md section 6 allows with attribution.
