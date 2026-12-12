"""Reference-BLAS context, triad rerun, and repeat-invocation spread.
Reads data/blas/trials.csv, data/summary.csv, data/rerun/*. Writes data/rerun/summary.txt and plots/blas-context.png.
Usage: python3 analyze_rerun.py"""
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

out = []
b = pd.read_csv("data/blas/trials.csv"); s = pd.read_csv("data/summary.csv")
bt = b.groupby(["m", "k", "n", "threads_env"]).seconds.agg(["median", "min", "max"])
out.append("Reference BLAS sgemm (OpenBLAS), 15 reps per row; GFLOP/s = 2MKN/time")
g = b.groupby(["m", "k", "n", "threads_env"]).gflops.agg(["median", "min", "max"]).round(1)
out.append(g.to_string())

# project kernels at the 9.96% scaling case (512^3, uniform, row-major B, tile 128)
sc = s[(s.group == "scaling") & (s["mode"] == "simd") & (s.m == 512) & (s.pattern == "uniform")]
rows = []
for t in (1, 8):
    pd_ = sc[(sc.threads == t) & (sc.kernel == "dense")].median_s.iloc[0]
    pc = sc[(sc.threads == t) & (sc.kernel == "csr")].median_s.iloc[0]
    bl = bt.loc[(512, 512, 512, t), "median"]
    rows.append((t, pd_ * 1e3, bl * 1e3, pc * 1e3))
out.append("\n512x512x512 at 9.96% density (ms): threads, project dense SIMD, BLAS dense, project CSR SIMD")
for t, a, bb, c in rows:
    out.append(f"  {t}: dense {a:.3f}  BLAS {bb:.3f}  CSR {c:.3f}   BLAS/dense speedup {a/bb:.1f}x   CSR/BLAS time {c/bb:.2f}")

def breakeven(m, k, n, target_s):
    d = s[(s.group == "density") & (s.m == m) & (s.k == k) & (s.n == n) & (s.pattern == "uniform") &
          (s.threads == 8) & (s.kernel == "csr") & (s["mode"] == "simd")].groupby("density_pct").median_s.median().sort_index()
    x, y = np.log(d.index.values), np.log(d.values)
    above = np.where(d.values >= target_s)[0]
    if len(above) == 0: return float("nan")
    i = above[0]
    if i == 0: return float(d.index[0])
    f = (np.log(target_s) - y[i-1]) / (y[i] - y[i-1])
    return float(np.exp(x[i-1] + f * (x[i] - x[i-1])))

out.append("\nEight-thread density at which project CSR (uniform) equals BLAS dense time; log-log interpolation between sampled densities.")
out.append("  Range uses the fastest and slowest of the 15 BLAS repetitions; the middle value uses the median.")
for (m, k, n) in ((512, 512, 512), (256, 1024, 384)):
    t = b[(b.m == m) & (b.k == k) & (b.n == n) & (b.threads_env == 8)].seconds
    out.append(f"  {m}x{k}x{n}: median-BLAS {breakeven(m,k,n,t.median()):.1f}%   fastest-BLAS {breakeven(m,k,n,t.min()):.1f}%   slowest-BLAS {breakeven(m,k,n,t.max()):.1f}%")

w = pd.read_csv("data/rerun/bandwidth30.csv")
out.append("\nTriad bandwidth rerun, 30 reps per thread count (GB/s)")
out.append(w.groupby("threads").gb_s.agg(["median", "min", "max"]).round(2).to_string())

c = pd.read_csv("data/rerun/same-case.txt", header=None, names="rep kernel nnz seconds convert_s flops footprint".split())
c["inv"] = np.repeat(np.arange(len(c) // 10), 10)
im = c.groupby(["inv", "kernel"]).seconds.median().unstack() * 1e3
out.append(f"\nSame case (512^3, 9.96%, 8 threads, SIMD) in {len(im)} separate invocations x 5 reps; per-invocation medians (ms)")
out.append(im.round(3).T.to_string())
for kname in ("dense", "csr"):
    out.append(f"  {kname}: invocation medians {im[kname].min():.3f}-{im[kname].max():.3f} ms (max/min {im[kname].max()/im[kname].min():.2f}x); "
               f"overall median {c[c.kernel==kname].seconds.median()*1e3:.3f} ms")
ratio = im["dense"] / im["csr"]
out.append(f"  dense/CSR ratio per invocation: {ratio.min():.1f}-{ratio.max():.1f}")
text = "\n".join(out); print(text); Path("data/rerun/summary.txt").write_text(text + "\n")

fig, ax = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
for A, (t, a, bb, cc) in zip(ax, rows):
    A.bar(["Project dense\n(SIMD)", "OpenBLAS\nsgemm", "Project CSR\n(SIMD, 9.96%)"], [a, bb, cc], color=["#1f77b4", "#6b6b6b", "#b5481f"])
    for i, v in enumerate([a, bb, cc]): A.text(i, v * 1.08, f"{v:.2f} ms", ha="center", fontsize=9)
    A.set_yscale("log"); A.set_title(f"512x512x512, {t} thread{'s' if t > 1 else ''}"); A.set_ylim(0.2, 60)
ax[0].set_ylabel("Median kernel time (ms, log scale)")
fig.suptitle("A tuned dense BLAS is far faster than the project's dense loop", fontsize=11)
fig.text(0.01, 0.005, "BLAS from a separate invocation (15 reps). Project kernels from the full sweep (5 reps); invocations vary by up to 1.8x, see report.", fontsize=8)
fig.tight_layout(rect=(0, 0.03, 1, 0.95)); fig.savefig("plots/blas-context.png", dpi=140)
