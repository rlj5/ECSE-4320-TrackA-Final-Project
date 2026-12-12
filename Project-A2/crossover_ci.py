"""Paired CSR/dense runtime ratio with 95% bootstrap CIs for the 50-100% density follow-up.
Pairs share shape, pattern, density, seed and repetition. Ratio < 1 means CSR is faster.
Usage: python3 crossover_ci.py [data/crossover/trials.csv] [--plots plots/crossover]"""
import argparse
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

ap = argparse.ArgumentParser()
ap.add_argument("trials", nargs="?", type=Path, default=Path("data/crossover/trials.csv"))
ap.add_argument("--plots", type=Path, default=Path("plots/crossover"))
a = ap.parse_args()
t = pd.read_csv(a.trials)
key = ["m", "k", "n", "pattern", "target_density", "seed", "rep", "nnz"]
w = t.pivot_table(index=key, columns="kernel", values="seconds").reset_index()
w["ratio"] = w["csr"] / w["dense"]
w["density_pct"] = 100 * w["nnz"] / (w["m"] * w["k"])
rng = np.random.default_rng(2026)
rows = []
for (m, pat, td), g in w.groupby(["m", "pattern", "target_density"]):
    r = g["ratio"].values
    bs = [np.median(rng.choice(r, len(r))) for _ in range(10000)]
    lo, hi = np.percentile(bs, [2.5, 97.5])
    rows.append(dict(m=m, pattern=pat, density_pct=g.density_pct.iloc[0], n=len(r), median_ratio=np.median(r),
                     ci_lo=lo, ci_hi=hi, csr_faster=int((r < 1).sum())))
out = pd.DataFrame(rows).sort_values(["m", "pattern", "density_pct"])
txt = out.to_string(index=False, float_format=lambda x: f"{x:.3f}")
print(txt)
(a.trials.parent / "paired-ci.txt").write_text(
    "Paired CSR/dense runtime ratio (<1: CSR faster); 95% bootstrap CI of the median over paired trials\n" + txt + "\n")

a.plots.mkdir(parents=True, exist_ok=True)
fig, ax = plt.subplots(2, 2, figsize=(10, 6.5), sharex=True, sharey=True)
for (m, pat), g in out.groupby(["m", "pattern"]):
    A = ax[0 if m == 512 else 1][0 if pat == "uniform" else 1]
    A.axhline(1, c="k", lw=1)
    A.errorbar(g.density_pct, g.median_ratio, yerr=[g.median_ratio - g.ci_lo, g.ci_hi - g.median_ratio],
               fmt="o-", c="#b5481f", capsize=4)
    A.set_title(f"{'512x512x512' if m == 512 else '256x1024x384'} | {pat}", fontsize=10)
for A in ax[1]: A.set_xlabel("Measured nonzero density of A (%)")
for A in ax[:, 0]: A.set_ylabel("CSR time / dense time (paired)")
fig.suptitle("Is CSR faster near 100% density? Median paired ratio with 95% bootstrap CI (n=10 pairs)", fontsize=11)
fig.text(0.01, 0.005, "Ratio below 1: CSR faster. A CI that includes 1 means the sample cannot separate the kernels.", fontsize=8)
fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig(a.plots / "ratio-ci.png", dpi=140)
