import argparse
from collections import defaultdict
import csv
from pathlib import Path
from statistics import median

from filter_charts import (
    BASELINE_SETTINGS, ceiling_comparison_chart, lookup_chart, space_chart, update_chart,
)

p = argparse.ArgumentParser()
p.add_argument("--data", type=Path, default=Path("data"))
p.add_argument("--plots", type=Path, default=Path("plots"))
args = p.parse_args()
args.plots.mkdir(parents=True, exist_ok=True)

def read(name):
    with (args.data / name).open(newline="") as f:
        return list(csv.DictReader(f))

def write(name, rows):
    with (args.data / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def group(rows, *fields):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[field] for field in fields)].append(row)
    return sorted(groups.items())

lookups = []
for (name, n, width, hashes, share), rows in group(
        read("lookup.csv"), "filter", "n", "width", "hashes", "negative_pct"):
    false_positives = sum(int(r["false_positives"]) for r in rows)
    trials = sum(int(r["negative_trials"]) for r in rows)
    n, width, hashes, share = map(int, (n, width, hashes, share))
    lookups.append(dict(
        filter=name, n=n, width=width, hashes=hashes, negative_pct=share,
        configs=len(rows), false_positives=false_positives, negative_trials=trials,
        fpr_pct=100 * false_positives / trials,
        zero_hit_upper_95_pct=300 / trials if not false_positives else "",
        bits_per_entry=median(int(r["bytes"]) * 8 / n for r in rows),
        capacity=int(rows[0]["capacity"]),
        median_build_s=median(float(r["build_s"]) for r in rows),
        max_retries=max(int(r["retries"]) for r in rows),
        median_mqueries_s=median(int(r["queries"]) / float(r["lookup_s"]) / 1e6
                                 for r in rows),
        median_p50_ns=median(float(r["p50_ns"]) for r in rows),
        median_p95_ns=median(float(r["p95_ns"]) for r in rows),
        median_p99_ns=median(float(r["p99_ns"]) for r in rows),
    ))
write("lookup-summary.csv", lookups)

targets = []
ceiling_cases = []
for (n,), size_rows in group(lookups, "n"):
    ceiling_settings = {}
    for (name,), rows in group(size_rows, "filter"):
        series = [r for r in rows if r["negative_pct"] == 0]
        series.sort(key=lambda r: r["bits_per_entry"])
        for target in (5, 1, .1):
            eligible = [r for r in series if
                        (r["fpr_pct"] or r["zero_hit_upper_95_pct"]) <= target]
            choice = min(eligible, key=lambda r: r["bits_per_entry"]) if eligible else None
            if target == 1 and choice:
                ceiling_settings[name] = choice["width"], choice["hashes"]
            targets.append(dict(filter=name, n=n, target_fpr_pct=target,
                                width=choice["width"] if choice else "",
                                hashes=choice["hashes"] if choice else "",
                                measured_fpr_pct=choice["fpr_pct"] if choice else "",
                                bits_per_entry=choice["bits_per_entry"] if choice else ""))
    space_chart([r for r in size_rows if r["negative_pct"] == 0],
                int(n), args.plots / f"space-{n}.png")
    lookup_chart(size_rows, int(n), args.plots / f"lookup-{n}.png")
    if ceiling_settings.keys() == BASELINE_SETTINGS.keys():
        selected_rows = [r for r in size_rows
                         if (r["width"], r["hashes"]) == ceiling_settings[r["filter"]]]
        ceiling_cases.append((int(n), selected_rows))
        if ceiling_settings != BASELINE_SETTINGS:
            lookup_chart(size_rows, int(n), args.plots / f"lookup-{n}-fpr-ceiling.png",
                         settings=ceiling_settings)
write("targets.csv", targets)
if len(ceiling_cases) == 2:
    ceiling_comparison_chart(ceiling_cases, args.plots / "lookup-fpr-ceiling.png")

updates = []
for (width, load), rows in group(read("updates.csv"), "width", "target_load"):
    insert = [int(r["attempts"]) / float(r["insert_s"]) / 1e6 for r in rows]
    accepted = [int(r["accepted"]) / float(r["insert_s"]) / 1e6 for r in rows]
    deletion = [int(r["deleted"]) / float(r["delete_s"]) / 1e6
                for r in rows if int(r["deleted"])]
    updates.append(dict(
        width=int(width), target_load_pct=100*float(load), seeds=len(rows),
        achieved_load_pct=100*median(float(r["start_load"]) for r in rows),
        median_prefill_failures=median(int(r["prefill_fail"]) for r in rows),
        median_attempt_mops=median(insert), median_accepted_mops=median(accepted),
        median_delete_mops=median(deletion) if deletion else "",
        median_failure_pct=100*median(1-int(r["accepted"])/int(r["attempts"]) for r in rows),
        median_kicks_per_attempt=median(int(r["kicks"])/int(r["attempts"]) for r in rows),
    ))
write("update-summary.csv", updates)

update_chart(updates, args.plots / "cuckoo-updates.png")
