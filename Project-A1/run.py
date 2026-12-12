import argparse
from contextlib import contextmanager
import csv
from itertools import count
import os
from pathlib import Path
import random
import select
import shutil
import subprocess
import sys
import tempfile

from analyze import summarize

ROOT = Path(__file__).resolve().parent
FLAGS = ["-O3", "-std=c11", "-Wall", "-Wextra"]
EVENTS = "cycles,instructions,task-clock,context-switches,cpu-migrations"
CONDITIONS = [("same", "idle"), ("same", "busy"),
              ("different", "idle"), ("different", "busy")]
FIELDS = ("rep order placement load cpu iterations seconds checksum user_s system_s "
          "involuntary_cs voluntary_cs").split()

def capture(*cmd):
    return subprocess.check_output(cmd, text=True)

def expand_list(text):
    cpus = set()
    for part in text.strip().split(","):
        first, separator, last = part.partition("-")
        cpus.update(range(int(first), int(last) + 1) if separator else [int(first)])
    return cpus

def cpu_path(cpu):
    return Path(f"/sys/devices/system/cpu/cpu{cpu}")

def verify_topology(a, b, c):
    if sys.platform != "linux":
        raise RuntimeError("Run this script in Bash on Linux")
    if min(a, b, c) < 0 or len({a, b, c}) != 3:
        raise RuntimeError("Choose three distinct nonnegative CPU IDs")
    allowed = os.sched_getaffinity(0)
    if not {a, b, c} <= allowed:
        raise RuntimeError(f"CPUs {a}, {b}, {c} must all be allowed. Allowed IDs: {sorted(allowed)}")
    memberships = [
        expand_list((cpu_path(cpu) / "topology/thread_siblings_list").read_text())
        for cpu in (a, b, c)
    ]
    if not {a, b} <= memberships[0] or memberships[0] != memberships[1]:
        raise RuntimeError(f"CPUs {a} and {b} are not exposed as SMT siblings")
    if c not in memberships[2] or memberships[0] & memberships[2]:
        raise RuntimeError(f"CPU {c} must be on a different physical core")
    print(f"Topology OK: CPU {a} and CPU {b} share a core. CPU {c} is on a separate core.",
          flush=True)

def run_foreground(cpu, bench, steps, perf_file=None):
    import resource

    cmd = ["taskset", "-c", str(cpu), str(bench), str(steps)]
    if perf_file:
        cmd = ["perf", "stat", "-x", ",", "-e", EVENTS, "-o", str(perf_file), "--", *cmd]
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = capture(*cmd).strip().split(",")
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    names = ["ru_utime", "ru_stime", "ru_nivcsw", "ru_nvcsw"]
    delta = [getattr(after, name) - getattr(before, name) for name in names]
    return float(result[0]), int(result[1]), delta

@contextmanager
def worker(cpu, bench, active):
    if not active:
        yield
        return
    with subprocess.Popen(["taskset", "-c", str(cpu), str(bench), "--background"],
                          stdout=subprocess.PIPE, text=True) as process:
        try:
            ready, _, _ = select.select([process.stdout], [], [], 5)
            if not ready or process.stdout.readline().strip() != "ready":
                raise RuntimeError("Background worker did not start on the requested CPU")
            yield
            if process.poll() is not None:
                raise RuntimeError("Background worker exited during a busy trial")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

def collect(path, reps, args, bench, steps, expected, perf=False):
    rng = random.Random(args.seed)
    with path.open("x", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        for rep in range(1, reps + 1):
            sequence = list(CONDITIONS)
            rng.shuffle(sequence)
            for order, (placement, load) in enumerate(sequence, 1):
                cpu = args.a if placement == "same" else args.c
                perf_file = path.parent / f"{rep}-{placement}-{load}-counters.csv" if perf else None
                with worker(args.b, bench, load == "busy"):
                    seconds, checksum, stats = run_foreground(cpu, bench, steps, perf_file)
                if checksum != expected or seconds <= 0:
                    raise RuntimeError(f"Invalid runtime or checksum in trial {rep} {placement} {load}")
                writer.writerow([rep, order, placement, load, cpu, steps,
                                 seconds, checksum, *stats])
                file.flush()
            print(f"{'Counters' if perf else 'Timing'} round {rep}/{reps} complete", flush=True)

def write_environment(path, args, steps):
    lines = [
        f"CPU A={args.a}, B={args.b}, C={args.c}",
        f"Iterations={steps}, rounds={args.reps}, randomization seed={args.seed}",
        "Compiler flags: " + " ".join(FLAGS),
        f"Allowed CPUs: {sorted(os.sched_getaffinity(0))}",
    ]
    for cmd in [("uname", "-a"), ("lscpu",), ("lscpu", "-e=CPU,CORE,SOCKET,NODE,ONLINE"),
                ("gcc", "--version"), ("python3", "--version")]:
        try:
            lines.append("\n$ " + " ".join(cmd) + "\n" + capture(*cmd).rstrip())
        except (OSError, subprocess.CalledProcessError) as error:
            lines.append(str(error))
    for path_to_read in [Path("/etc/os-release"), Path("/sys/devices/system/cpu/smt/active")]:
        if path_to_read.is_file():
            lines.append(f"\n{path_to_read}:\n{path_to_read.read_text().strip()}")
    settings = ("scaling_driver", "scaling_governor", "scaling_min_freq",
                "scaling_max_freq", "cpuinfo_max_freq")
    for cpu in (args.a, args.b, args.c):
        for setting in settings:
            source = cpu_path(cpu) / "cpufreq" / setting
            value = source.read_text().strip() if source.is_file() else "unavailable"
            lines.append(f"cpu{cpu} {setting}: {value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def perf_pass(out, args, bench, steps, expected):
    directory = out / "perf"
    directory.mkdir()
    status = directory / "status.txt"
    if not shutil.which("perf"):
        status.write_text("perf executable unavailable. See timing-trials.csv for OS metrics.\n")
        print(status.read_text().strip(), flush=True)
        return
    version = subprocess.run(["perf", "--version"], text=True, capture_output=True)
    (directory / "version.txt").write_text(version.stdout + version.stderr)
    try:
        run_foreground(args.a, bench, steps, directory / "probe-counters.csv")
        collect(directory / "trials.csv", min(args.reps, 3), args, bench, steps, expected, perf=True)
        message = "Counter pass complete. Inspect CSVs for individually unsupported events."
    except subprocess.CalledProcessError as error:
        message = f"Counter pass incomplete (exit {error.returncode}). Check perf stderr and timing-trials.csv."
    status.write_text(message + "\n")
    print(message, flush=True)

def next_run_directory():
    data_root = ROOT / "data"
    data_root.mkdir(exist_ok=True)
    for number in count(1):
        name = f"run-{number:03d}"
        candidate = data_root / name
        if (ROOT / "plots" / name).exists():
            continue
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate

def main():
    parser = argparse.ArgumentParser(description="Project A1 CPU affinity and SMT benchmark")
    parser.add_argument("--a", type=int, default=2, help="foreground CPU on the shared core")
    parser.add_argument("--b", type=int, default=3, help="background CPU, an SMT sibling of A")
    parser.add_argument("--c", type=int, default=4, help="foreground CPU on a separate core")
    parser.add_argument("--reps", type=int, default=10, help="rounds, four conditions per round")
    parser.add_argument("--steps", type=int, help="iterations per trial, default calibrated to about one second")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--out", type=Path, help="new directory for this run's results")
    parser.add_argument("--plot-dir", type=Path, help="directory for the generated plot")
    parser.add_argument("--check", action="store_true", help="verify CPU topology and exit")
    parser.add_argument("--perf", action="store_true", help="attempt a separate hardware counter pass")
    args = parser.parse_args()
    if args.reps <= 0 or (args.steps is not None and not 0 < args.steps < 2**64):
        parser.error("Use a positive repetition count and 1 to 2^64-1 steps")
    verify_topology(args.a, args.b, args.c)
    if args.check:
        return
    try:
        import matplotlib
    except ImportError as error:
        raise RuntimeError("Matplotlib is missing. On Ubuntu or Debian, run bash setup.sh.") from error

    if args.out is None:
        out = next_run_directory()
        default_plot_dir = ROOT / "plots" / out.name
    else:
        out = args.out.resolve()
        out.mkdir(parents=True, exist_ok=False)
        default_plot_dir = out
    plot_dir = args.plot_dir.resolve() if args.plot_dir else default_plot_dir
    with tempfile.TemporaryDirectory(prefix="a1-") as directory:
        bench = Path(directory) / "bench"
        subprocess.run(["gcc", *FLAGS, str(ROOT / "bench.c"), "-o", str(bench)], check=True)
        _, tiny_checksum, _ = run_foreground(args.a, bench, 3)
        if tiny_checksum != 11177516664432764457:
            raise RuntimeError("Three-iteration checksum does not match the reference")
        steps = args.steps
        if steps is None:
            calibration = 50_000_000
            seconds, _, _ = run_foreground(args.a, bench, calibration)
            steps = max(1, min(4_000_000_000, round(calibration / max(seconds, 1e-6))))
        a_seconds, expected, _ = run_foreground(args.a, bench, steps)
        c_seconds, c_checksum, _ = run_foreground(args.c, bench, steps)
        if expected != c_checksum:
            raise RuntimeError("Pilot checksums differ")
        print(f"Pilots: {steps:,} iterations; CPU {args.a} {a_seconds:.3f} s, "
              f"CPU {args.c} {c_seconds:.3f} s; checksum {expected}", flush=True)
        write_environment(out / "environment.txt", args, steps)
        (out / "validation.txt").write_text(
            f"Three-iteration reference: {tiny_checksum}\nPilot checksum on both CPUs: {expected}\n"
            f"Pilot seconds on CPU {args.a}: {a_seconds}\nPilot seconds on CPU {args.c}: {c_seconds}\n"
        )
        collect(out / "timing-trials.csv", args.reps, args, bench, steps, expected)
        summarize(out / "timing-trials.csv", out, plot_dir)
        print(f"Data: {out}\nPlot: {plot_dir / 'smt-interaction.png'}", flush=True)
        if args.perf:
            perf_pass(out, args, bench, steps, expected)

if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Project A1: {error}")

