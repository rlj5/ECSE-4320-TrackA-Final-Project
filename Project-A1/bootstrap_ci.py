"""Bootstrap 95% CIs for median slowdowns and the interaction (seed 2026, 10,000 resamples).
Trials are resampled with replacement within each condition (unpaired).
Usage: python3 bootstrap_ci.py [data/timing-trials.csv]"""
import csv, sys
import numpy as np
from pathlib import Path

def load(path, min_rep):
    g = {}
    for r in csv.DictReader(Path(path).open(newline="")):
        if int(r["rep"]) >= min_rep:
            g.setdefault((r["placement"], r["load"]), []).append(float(r["seconds"]))
    return {k: np.array(v) for k, v in g.items()}

def slow(m, p):
    return 100 * (m[p, "busy"] / m[p, "idle"] - 1)

def boot(g, rng, n=10000):
    pt = {k: np.median(v) for k, v in g.items()}
    s, d = [], []
    for _ in range(n):
        m = {k: np.median(rng.choice(v, len(v))) for k, v in g.items()}
        s.append(slow(m, "same")); d.append(slow(m, "different"))
    s, d = np.array(s), np.array(d)
    est = (slow(pt, "same"), slow(pt, "different"), slow(pt, "same") - slow(pt, "different"))
    return est, (s, d, s - d)

def main(path):
    rng, out = np.random.default_rng(2026), []
    for min_rep, label in ((1, "all 10 rounds"), (3, "rounds 3-10 (post hoc warm-up exclusion)")):
        g = load(path, min_rep); est, bs = boot(g, rng)
        out.append(f"[{label}] n per condition = {len(g['same', 'idle'])}")
        for name, e, b in zip(("same-core slowdown (%)", "different-core slowdown (%)", "interaction (pp)"), est, bs):
            lo, hi = np.percentile(b, [2.5, 97.5])
            out.append(f"  {name:28s}{e:+7.2f}  95% CI [{lo:+.2f}, {hi:+.2f}]")
        for k in sorted(g):
            q1, q3 = np.percentile(g[k], [25, 75]); out.append(f"  IQR {k[0]:>9}/{k[1]}: {1000*(q3-q1):.1f} ms")
    text = "\n".join(out); print(text)
    (Path(path).parent / "bootstrap-ci.txt").write_text(text + "\n")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/timing-trials.csv")
