"""Three-panel figure: run order, trimmed strips with median CIs, slowdown/interaction CIs.
Usage: python3 plot_results.py data/timing-trials.csv --plot-dir plots"""
import argparse, csv
from pathlib import Path
from bootstrap_ci import load, boot as shared_boot
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

C = [("same", "idle"), ("same", "busy"), ("different", "idle"), ("different", "busy")]
COL = {"idle": "#697c94", "busy": "#18756e"}
NAME = {"same": "Same core (CPU 2)", "different": "Different core (CPU 4)"}
WARM = 2  # rounds 1-2: post hoc warm-up label

ap = argparse.ArgumentParser()
ap.add_argument("trials", type=Path)
ap.add_argument("--plot-dir", type=Path, default=Path("plots"))
a = ap.parse_args()
rows = list(csv.DictReader(a.trials.open(newline="")))
rng = np.random.default_rng(2026)

def groups(min_rep):
    g = {c: [] for c in C}
    for r in rows:
        if int(r["rep"]) >= min_rep:
            g[r["placement"], r["load"]].append(1000 * float(r["seconds"]))
    return {k: np.array(v) for k, v in g.items()}

def boot(g, n=10000):
    s, d, mdn = [], [], {c: [] for c in C}
    for _ in range(n):
        m = {k: np.median(rng.choice(v, len(v))) for k, v in g.items()}
        for k in C: mdn[k].append(m[k])
        s.append(100 * (m["same", "busy"] / m["same", "idle"] - 1))
        d.append(100 * (m["different", "busy"] / m["different", "idle"] - 1))
    s, d = np.array(s), np.array(d)
    return s, d, s - d, {k: np.percentile(v, [2.5, 97.5]) for k, v in mdn.items()}

def pt(g):
    m = {k: np.median(v) for k, v in g.items()}
    s = 100 * (m["same", "busy"] / m["same", "idle"] - 1)
    d = 100 * (m["different", "busy"] / m["different", "idle"] - 1)
    return s, d, s - d

fig, ax = plt.subplots(1, 3, figsize=(17, 5.6), gridspec_kw={"width_ratios": [1.25, 1, 1.15]})

# (a) run order
A = ax[0]
for r in rows:
    x = (int(r["rep"]) - 1) * 4 + int(r["order"])
    mk = "o" if r["placement"] == "same" else "s"
    A.scatter(x, 1000 * float(r["seconds"]), c=COL[r["load"]], marker=mk, s=28)
A.axvspan(0.5, WARM * 4 + 0.5, color="#f2c14e", alpha=0.25, label="rounds 1-2 (warm-up, labelled post hoc)")
A.set_xlabel("Trial index in execution order (4 per round)"); A.set_ylabel("Foreground runtime (ms)")
A.set_title("(a) Run order: most slow trials are in rounds 1-2")
from matplotlib.lines import Line2D
A.legend(handles=[Line2D([], [], marker="o", ls="", c=COL["idle"], label="idle"),
                  Line2D([], [], marker="o", ls="", c=COL["busy"], label="busy"),
                  Line2D([], [], marker="o", ls="", c="k", label="same core"),
                  Line2D([], [], marker="s", ls="", c="k", label="different core"),
                  plt.Rectangle((0, 0), 1, 1, color="#f2c14e", alpha=0.25, label="rounds 1-2 (warm-up*)")],
         fontsize=8, loc="upper right")

# (b) trimmed strips + bootstrap CI on the median
g3 = groups(WARM + 1); s3, d3, i3, mci = boot(g3)
B = ax[1]
for j, c in enumerate(C):
    xs = j + rng.uniform(-0.15, 0.15, len(g3[c]))
    B.scatter(xs, g3[c], c=COL[c[1]], s=22, alpha=0.8)
    lo, hi = mci[c]; med = np.median(g3[c])
    B.errorbar(j, med, yerr=[[med - lo], [hi - med]], c="k", capsize=6, lw=2, marker="_", ms=22)
B.set_xticks(range(4)); B.set_xticklabels(["same\nidle", "same\nbusy", "diff\nidle", "diff\nbusy"])
B.set_ylabel("Foreground runtime (ms)")
B.set_title(f"(b) Rounds 3-10 (n={len(g3[C[0]])}/cond.): median, 95% bootstrap CI")

# (c) slowdown and interaction CIs, both analyses
rs = np.random.default_rng(2026)  # same call order as bootstrap_ci.main -> identical CIs
e10, b10 = shared_boot(load(a.trials, 1), rs); e3, b3 = shared_boot(load(a.trials, WARM + 1), rs)
Cx = ax[2]
labels = ["Same-core\nslowdown (%)", "Different-core\nslowdown (%)", "Interaction\n(pp, same - diff)"]
for k, (p, boots, style, lab) in enumerate([(e10, b10, "open", "All 10 rounds (primary)"),
                                            (e3, b3, "fill", "Rounds 3-10 (sensitivity)")]):
    for r_, (est, bs) in enumerate(zip(p, boots)):
        lo, hi = np.percentile(bs, [2.5, 97.5]); y = r_ + (0.14 if style == "fill" else -0.14)
        Cx.errorbar(est, y, xerr=[[est - lo], [hi - est]], fmt="o", c="#18756e",
                    mfc="white" if style == "open" else "#18756e", capsize=4, label=lab if r_ == 0 else None)
Cx.axvline(0, c="k", lw=1)
Cx.set_yticks(range(3)); Cx.set_yticklabels(labels); Cx.invert_yaxis()
Cx.set_xlabel("Percent / percentage points"); Cx.legend(fontsize=8, loc="center right")
Cx.set_title("(c) Effects with 95% CIs; the interaction CI spans 0")

fig.suptitle("A1: foreground slowdown from a busy sibling-CPU worker (WSL2, AMD Ryzen 7 5825U)", fontsize=13)
fig.text(0.01, 0.005, "*Warm-up label applied after seeing the data. CIs: bootstrap over trials within each condition, 10,000 resamples, seed 2026.",
         fontsize=8)
fig.tight_layout(rect=(0, 0.03, 1, 0.95))
a.plot_dir.mkdir(parents=True, exist_ok=True)
fig.savefig(a.plot_dir / "smt-analysis.png", dpi=140)
print("saved", a.plot_dir / "smt-analysis.png")
