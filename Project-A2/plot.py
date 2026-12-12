import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

from figure_details import (
    crossover_chart, density_chart, layout_chart, roofline_chart, scaling_chart, working_set_chart,
)

p = argparse.ArgumentParser()
p.add_argument("--data", type=Path, default=Path("data"))
p.add_argument("--plots", type=Path, default=Path("plots"))
p.add_argument("--peak-gflops", type=float)
p.add_argument("--cache-mib", nargs="*", type=float, default=[])
args = p.parse_args()
if args.peak_gflops is not None and args.peak_gflops <= 0:
    p.error("Peak GFLOP/s must be positive")
args.plots.mkdir(parents=True, exist_ok=True)

keys = "group mode m k n target_density pattern layout tile threads kernel".split()
groups = defaultdict(list)
with (args.data / "trials.csv").open(newline="") as f:
    for row in csv.DictReader(f):
        groups[tuple(row[key] for key in keys)].append(row)

summary = []
for key, rows in groups.items():
    row = dict(zip(keys, key))
    for field in ("m", "k", "n", "tile", "threads"):
        row[field] = int(row[field])
    for field in ("nnz", "flops", "footprint_bytes"):
        row[field] = float(rows[0][field])
    times = sorted(float(trial["seconds"]) for trial in rows)
    row.update(samples=len(times), min_s=times[0], median_s=median(times), max_s=times[-1],
               conversion_s=median(float(trial["convert_s"]) for trial in rows))
    row["density_pct"] = 100 * row["nnz"] / (row["m"] * row["k"])
    row["gflops"] = row["flops"] / row["median_s"] / 1e9
    row["intensity"] = row["flops"] / row["footprint_bytes"]
    summary.append(row)
with (args.data / "summary.csv").open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(summary[0]))
    writer.writeheader()
    writer.writerows(summary)

densities = defaultdict(list)
for row in summary:
    if row["group"] == "density":
        densities[row["m"], row["k"], row["n"], row["pattern"]].append(row)

amortization = []
crossover_cases = []
for (m, k, n, pattern), rows in sorted(densities.items()):
    series = {kernel: sorted((r for r in rows if r["kernel"] == kernel),
                             key=lambda r: r["density_pct"])
              for kernel in ("dense", "csr")}
    ratios = []
    for dense, csr in zip(series["dense"], series["csr"]):
        x = csr["density_pct"]
        delta = dense["median_s"] - csr["median_s"]
        ratios.append((x, delta))
        calls = int(csr["conversion_s"] / delta) + 1 if delta > 0 else ""
        amortization.append((m, k, n, pattern, x, dense["median_s"], csr["median_s"],
                             csr["conversion_s"], calls))
    brackets = [(x0, x1) for (x0, d0), (x1, d1) in zip(ratios, ratios[1:]) if d0 * d1 < 0]
    ties = [x for x, delta in ratios if delta == 0]
    print(f"{m}x{k} times {k}x{n}, {pattern}: "
          f"crossing brackets {brackets or 'none'}, exact ties {ties or 'none'}")
    density_chart(series, brackets, ties, (m, k, n, pattern),
                  args.plots / f"density-{m}-{k}-{n}-{pattern}.png")
    if ratios and ratios[0][0] >= 40 and ratios[-1][0] == 100:
        crossover_cases.append(((m, k, n, pattern), series, brackets))

if len(crossover_cases) == 4:
    crossover_chart(crossover_cases, args.plots / "density-crossover.png")

with (args.data / "amortization.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow("m k n pattern density_pct dense_s csr_s conversion_s min_calls_for_win".split())
    writer.writerows(amortization)

scaling = [r for r in summary if r["group"] == "scaling"]
if scaling:
    scaling_chart(scaling, args.plots / "scaling.png")

cache = [r for r in summary if r["group"] == "cache"]
if cache:
    working_set_chart(cache, args.cache_mib, args.plots / "working-set.png")

layout = [r for r in summary if r["group"] == "layout"]
if layout:
    layout_chart(layout, args.plots / "layout.png")

if args.peak_gflops and cache:
    with (args.data / "bandwidth.csv").open(newline="") as f:
        bw = median(float(r["gb_s"]) for r in csv.DictReader(f)
                    if int(r["threads"]) == cache[0]["threads"])
    points = [r for r in summary if r["group"] in ("cache", "density")]
    roofline_chart(points, bw, args.peak_gflops, cache[0]["threads"],
                   args.plots / "roofline.png")
