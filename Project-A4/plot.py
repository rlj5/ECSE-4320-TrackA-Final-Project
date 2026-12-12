import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

from concurrency_charts import mixed_comparison_chart, sharing_chart, table_chart

p = argparse.ArgumentParser()
p.add_argument("--data", type=Path, default=Path("data"))
p.add_argument("--plots", type=Path, default=Path("plots"))
args = p.parse_args()
args.plots.mkdir(parents=True, exist_ok=True)

def data(name):
    with (args.data / name).open(newline="") as f:
        return list(csv.DictReader(f))

def groups(rows, *fields):
    grouped = defaultdict(list)
    for row in rows:
        grouped[tuple(row[field] for field in fields)].append(row)
    return sorted(grouped.items())

def write(name, rows):
    with (args.data / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

summary = []
for (lock, workload, pattern, keys, threads), rows in groups(
        data("table.csv"), "lock", "workload", "pattern", "keys", "threads"):
    rates = [int(r["operations"]) / float(r["seconds"]) / 1e6 for r in rows]
    summary.append(dict(
        lock=lock, workload=workload, pattern=pattern, keys=int(keys), threads=int(threads),
        repetitions=len(rows), median_mops=median(rates), min_mops=min(rates), max_mops=max(rates),
        median_success_pct=median(100*int(r["successes"])/int(r["operations"]) for r in rows),
        median_p95_ns=median(float(r["p95_ns"]) for r in rows),
        median_p99_ns=median(float(r["p99_ns"]) for r in rows)))
for _, rows in groups(summary, "lock", "workload", "pattern", "keys"):
    base = next(r["median_mops"] for r in rows if r["threads"] == 1)
    for row in rows:
        row["speedup"] = row["median_mops"] / base
        n, s = row["threads"], row["speedup"]
        row["amdahl_effective_serial"] = (n/s - 1)/(n - 1) if n > 1 else ""
write("table-summary.csv", summary)

for (keys,), size_rows in groups(summary, "keys"):
    mixed = [row for row in size_rows if row["workload"] == "mixed"]
    for (workload, pattern), matching in groups(size_rows, "workload", "pattern"):
        table_chart(matching, int(keys), workload, pattern,
                    args.plots / f"table-{keys}-{workload}-{pattern}.png",
                    scale_rows=mixed if workload == "mixed" else None)

largest = max(row["keys"] for row in summary)
largest_mixed = [row for row in summary if row["keys"] == largest and row["workload"] == "mixed"]
if ({row["pattern"] for row in largest_mixed} == {"hot", "uniform"}
        and min(row["repetitions"] for row in largest_mixed) > 1):
    mixed_comparison_chart(largest_mixed, largest, args.plots / "mixed-contention.png")

sharing = []
for (layout, threads), rows in groups(data("sharing.csv"), "layout", "threads"):
    rates = [int(r["operations"]) / float(r["seconds"]) / 1e6 for r in rows]
    sharing.append(dict(layout=layout, threads=int(threads), repetitions=len(rows),
                        cache_line_bytes=int(rows[0]["cache_line_bytes"]), median_minc_s=median(rates),
                        min_minc_s=min(rates), max_minc_s=max(rates)))
write("sharing-summary.csv", sharing)
sharing_chart(sharing, args.plots / "false-sharing.png")
