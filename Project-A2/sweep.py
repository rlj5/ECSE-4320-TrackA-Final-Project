import argparse
import csv
import os
import random
import subprocess
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--threads", nargs="+", type=int, required=True)
p.add_argument("--reps", type=int, default=5)
p.add_argument("--cache-k", nargs="+", type=int,
               default=[32, 128, 512, 2048, 8192])
p.add_argument("--triad-elements", type=int, default=16777216)
scope = p.add_mutually_exclusive_group()
scope.add_argument("--quick", action="store_true")
scope.add_argument("--crossover", action="store_true",
                   help="Remeasure 50–100%% density in a separate dataset")
args = p.parse_args()
if args.threads[0] != 1 or sorted(set(args.threads)) != args.threads:
    p.error("Pass increasing physical-core counts beginning with 1")

env = dict(os.environ, OMP_PLACES=os.environ.get("OMP_PLACES", "cores"),
           OMP_PROC_BIND=os.environ.get("OMP_PROC_BIND", "close"), OMP_DYNAMIC="FALSE")

def invoke(mode, *argv):
    return subprocess.check_output([f"./bench-{mode}", *map(str, argv)],
                                   env=env, text=True).splitlines()

for mode in ("scalar", "simd"):
    for threads in sorted({1, args.threads[-1]}):
        for seed in (7, 19):
            for density, pattern in ((0.0, "uniform"), (0.27, "uniform"),
                                     (0.27, "clustered"), (1.0, "clustered")):
                for layout in ("row", "column"):
                    invoke(mode, 19, 31, 37, density, pattern, layout,
                           16, threads, 1, seed, 1)
print("Full reference checks passed", flush=True)

out = Path("data/crossover" if args.crossover else "data/quick" if args.quick else "data")
out.mkdir(parents=True, exist_ok=True)
top = args.threads[-1]
cases = []

def add(group, mode, m, k, n, density, pattern="uniform", layout="row",
        tile=128, threads=top, seed=42):
    cases.append((group, mode, m, k, n, density, pattern, layout, tile, threads, seed))

if args.quick:
    for d in (0.02, 0.10, 0.50, 1.0):
        add("density", "simd", 64, 128, 64, d)
else:
    for shape in ((512, 512, 512), (256, 1024, 384)):
        for structure in ("uniform", "clustered"):
            densities = ((.50, .60, .70, .80, .90, 1.0) if args.crossover else
                         (.001, .003, .01, .03, .05, .10, .20, .30, .40, .50, 1.0))
            for d in densities:
                for seed in (42, 71):
                    add("density", "simd", *shape, d, pattern=structure, seed=seed)
if not args.quick and not args.crossover:
    for mode in ("scalar", "simd"):
        for threads in args.threads:
            add("scaling", mode, 512, 512, 512, .10, threads=threads)
    for k in args.cache_k:
        add("cache", "simd", 128, k, 512, .10)
    for layout in ("row", "column"):
        for tile in (32, 128, 512):
            add("layout", "simd", 512, 512, 512, .10, layout=layout, tile=tile)

random.Random(2026).shuffle(cases)
fields = "group mode m k n target_density pattern layout tile threads seed".split()
with (out / "trials.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(fields + "rep kernel nnz seconds convert_s flops footprint_bytes".split())
    for index, case in enumerate(cases, 1):
        group, mode, m, k, n, d, pattern, layout, tile, threads, seed = case
        for line in invoke(mode, m, k, n, d, pattern, layout, tile, threads, args.reps, seed, 0):
            writer.writerow([*case, *line.split(",")])
        f.flush()
        if index % 10 == 0 or index == len(cases):
            print(f"Completed {index}/{len(cases)} configurations", flush=True)

if not args.crossover:
    with (out / "bandwidth.csv").open("w", newline="") as f:
        for j, threads in enumerate(sorted({1, top})):
            count = min(args.triad_elements, 65536) if args.quick else args.triad_elements
            lines = invoke("simd", "triad", count, threads, args.reps)
            f.write("\n".join(lines if j == 0 else lines[1:]) + "\n")

