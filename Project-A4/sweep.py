import argparse
import csv
import os
from pathlib import Path
import random
import subprocess

p = argparse.ArgumentParser()
p.add_argument("--threads", nargs="+", type=int, required=True)
p.add_argument("--sizes", nargs="+", type=int, default=[10000, 100000, 1000000])
p.add_argument("--seeds", nargs="+", type=int, default=[17, 29, 43])
p.add_argument("--ops", type=int, default=300000)
p.add_argument("--sharing-iters", type=int, default=1000000)
p.add_argument("--stress-ops", type=int, default=25000)
p.add_argument("--output", type=Path)
p.add_argument("--quick", action="store_true")
args = p.parse_args()
if (args.threads != sorted(set(args.threads)) or args.threads[0] != 1 or
        args.threads[-1] > min(256, len(os.sched_getaffinity(0)))):
    p.error("Pass increasing allowed worker counts beginning with 1")
if min(args.sizes + [args.ops, args.sharing_iters, args.stress_ops]) < 1 or min(args.seeds) < 0:
    p.error("Use positive experiment dimensions and nonnegative seeds")

binary = os.environ.get("BENCH", "./bench")
if "A4_THROUGHPUT_ONLY" in os.environ:
    p.error("Unset A4_THROUGHPUT_ONLY before running the full benchmark harness")
output = args.output or Path("data/quick" if args.quick else "data")
output.mkdir(parents=True, exist_ok=True)
sizes = [10000] if args.quick else args.sizes
seeds = [args.seeds[0]] if args.quick else args.seeds
ops = min(10000, args.ops) if args.quick else args.ops
iters = min(50000, args.sharing_iters) if args.quick else args.sharing_iters
stress_ops = min(3000, args.stress_ops) if args.quick else args.stress_ops
locks = ("global", "striped")
workloads = (("lookup", "uniform"), ("insert", "uniform"), ("erase", "uniform"),
             ("mixed", "uniform"), ("mixed", "hot"))

def run(*cmd):
    return subprocess.check_output([binary, *map(str, cmd)], text=True).strip()

with (output / "stress.txt").open("w") as f:
    for lock in locks:
        for threads in sorted({1, args.threads[-1]}):
            for seed in seeds:
                result = run("stress", lock, threads, stress_ops, seed)
                f.write(f"{lock} threads={threads} ops_per_worker={stress_ops} seed={seed}: {result}\n")
                f.flush()
print("Randomized stress checks passed", flush=True)

cases = [(lock, workload, pattern, n, threads, seed)
         for lock in locks for workload, pattern in workloads
         for n in sizes for threads in args.threads for seed in seeds]
random.Random(2026).shuffle(cases)
with (output / "table.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(("lock workload pattern keys threads seed operations seconds "
                     "successes samples p95_ns p99_ns").split())
    for index, case in enumerate(cases, 1):
        lock, workload, pattern, n, threads, seed = case
        writer.writerow([*case, *run("bench", lock, workload, pattern, n, threads, ops, seed).split(",")])
        f.flush()
        if index % 10 == 0 or index == len(cases):
            print(f"Table trials: {index}/{len(cases)}", flush=True)

cases = [(layout, threads, rep) for layout in ("compact", "padded")
         for threads in args.threads for rep in range(1, len(seeds) + 1)]
random.Random(2027).shuffle(cases)
with (output / "sharing.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow("layout threads rep operations seconds cache_line_bytes".split())
    for layout, threads, rep in cases:
        writer.writerow([layout, threads, rep, *run("sharing", layout, threads, iters).split(",")])

