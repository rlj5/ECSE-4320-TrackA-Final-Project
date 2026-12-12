import argparse
import csv
import os
from pathlib import Path
import random
import subprocess

p = argparse.ArgumentParser()
p.add_argument("--sizes", nargs="+", type=int, default=[100000, 1000000])
p.add_argument("--seeds", nargs="+", type=int, default=[17, 29, 43])
p.add_argument("--negatives", type=int, default=1000000)
p.add_argument("--queries", type=int, default=500000)
p.add_argument("--update-slots", type=int, default=1000000)
p.add_argument("--update-batch", type=int, default=4096)
p.add_argument("--output", type=Path)
p.add_argument("--quick", action="store_true")
args = p.parse_args()
if (min(args.sizes + [args.negatives, args.queries, args.update_batch]) < 1
        or args.update_slots < 8 or min(args.seeds) < 0):
    p.error("Use positive dimensions, at least eight update slots, and nonnegative seeds")

binary = os.environ.get("BENCH", "./bench")
configs = ([("bloom", width, hashes) for width, hashes in
            [(8, 4), (12, 6), (16, 7), (24, 8), (32, 8)]]
           + [("xor", width, 0) for width in (5, 7, 8, 10, 12, 16)]
           + [("cuckoo", width, 0) for width in (7, 8, 10, 12, 13, 16)])
sizes, seeds = args.sizes, args.seeds
queries, negatives = args.queries, args.negatives
update_slots, update_batch = args.update_slots, args.update_batch
loads = (.50, .70, .85, .90, .94, .97, .99)
widths = (8, 12, 16)
if args.quick:
    configs = [("bloom", 12, 6), ("xor", 12, 0), ("cuckoo", 12, 0)]
    sizes, seeds, queries, negatives = [20000], [17], 16000, 25000
    update_slots, update_batch, loads, widths = 16384, 128, (.50, .90, .99), (12,)

dest = args.output or Path("data/quick" if args.quick else "data")
dest.mkdir(parents=True, exist_ok=True)
subprocess.run([binary, "selftest"], check=True)

def run(*command):
    response = subprocess.check_output([binary, *map(str, command)], text=True)
    return list(csv.reader(response.splitlines()))

jobs = [(name, n, width, hashes, seed) for name, width, hashes in configs
        for n in sizes for seed in seeds]
random.Random(2026).shuffle(jobs)
with (dest / "lookup.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(("filter n width hashes seed negative_pct false_positives negative_trials "
                     "bytes capacity build_s retries queries lookup_s samples p50_ns p95_ns p99_ns").split())
    for index, job in enumerate(jobs, 1):
        name, n, width, hashes, seed = job
        for row in run("lookup", name, n, width, hashes, negatives, queries, seed):
            writer.writerow([*job, *row])
        f.flush()
        if index % 10 == 0 or index == len(jobs):
            print(f"Lookups complete: {index}/{len(jobs)} configurations", flush=True)

jobs = [(width, load, seed) for width in widths for load in loads for seed in seeds]
random.Random(2027).shuffle(jobs)
with (dest / "updates.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(("width target_load seed slots start_load prefill_fail attempts accepted "
                     "deleted kicks insert_s delete_s").split())
    for index, job in enumerate(jobs, 1):
        width, load, seed = job
        for row in run("updates", update_slots, width, load, update_batch, seed):
            writer.writerow([*job, *row])
        f.flush()
        if index % 10 == 0 or index == len(jobs):
            print(f"Updates complete: {index}/{len(jobs)} configurations", flush=True)

