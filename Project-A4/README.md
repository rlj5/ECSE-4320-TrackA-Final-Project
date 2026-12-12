# Project A4 — Concurrent Data Structures and Memory Coherence

This project compares a fixed-bucket integer hash table protected by one
global mutex with the same table protected by 64 lock stripes. An insert
adds a key only if absent and reports whether it succeeded. Find returns
a copied value or absence. Erase reports whether it removed a key.

## Completed run

Read the [report](REPORT.md) for throughput, tail latency, Amdahl's Law,
and false sharing. The full run completed 360 [table trials](data/table.csv)
and 24 [counter trials](data/sharing.csv). Both lock designs passed the
[logged ThreadSanitizer checks](data/race-check.log). The
[environment log](data/environment.txt) records the CPU selection and
the unavailable perf counters. See also the [full-run log](data/full-run.log)
and [plots](plots/).

## Build and choose cores

    sudo apt update
    sudo apt install build-essential python3 python3-matplotlib python3-pil git util-linux unzip
    make
    lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE
    taskset -pc $$
    cat /sys/devices/system/cpu/cpu*/cache/index0/coherency_line_size | sort -u
    read -r -p 'Comma-separated allowed physical-core CPU IDs: ' CPUS
    taskset -c "$CPUS" python3 sweep.py --quick --threads 1 2
    python3 plot.py --data data/quick --plots plots/quick

Choose one allowed logical CPU per physical core, preferably on one NUMA
node and of the same core type. Worker IDs map to the lowest selected CPU
IDs in ascending order. Replace 2 with 1 if you have one physical core;
use a machine with multiple physical cores for final scaling. The false-
sharing build defaults to a 64-byte coherence line. If your line size
differs, rebuild with make -B LINE_SIZE=<size> and use that flag for other
targets too. Report the CPU IDs and line size.

## Race detection

    make bench-tsan
    for lock in global striped; do
        for seed in 17 29 43; do
            taskset -c "$CPUS" ./bench-tsan stress "$lock" 4 20000 "$seed" || break
        done
    done

Adjust 4 to the number of tested physical cores. Inspect stderr, and
record the tool version, command, and results. If ThreadSanitizer cannot
run, Helgrind is an alternative when available:

    make bench-debug
    valgrind --tool=helgrind --error-exitcode=1 ./bench-debug stress striped 4 10000 17

Run the alternative for both locks under the same CPU selection. If no
race detector is usable, document the error and run stronger randomized
stress over more seeds, operations, and thread counts. Stress verifies
all operation results and complete final state against a sequential
reference when workers own disjoint keys. A shared-key phase checks
insertion/deletion accounting and final membership for every key. Shared
timestamp order is not recorded, so the accounting phase does not prove
linearizability for all histories.

## Record the environment and collect results

    mkdir -p data
    {
        uname -a
        cat /etc/os-release
        lscpu
        lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE
        g++ --version
        make -B -n bench
        grep -H . /sys/devices/system/cpu/cpufreq/policy*/scaling_governor 2>/dev/null || true
        printf 'CPU list=%s\n' "$CPUS"
    } > data/environment.txt

    taskset -c "$CPUS" python3 sweep.py --threads 1 2 4 8 \
        --sizes 10000 100000 1000000 --seeds 17 29 43 \
        --ops 300000 --sharing-iters 1000000
    python3 plot.py

The submitted sweep used 1, 2, 4, and 8 workers on guest CPUs 0,2,4,6,8,10,12,14. Adjust the sweep if fewer physical cores are available. Run on an
otherwise idle machine. Document the SMT state, frequency settings, and
full commands. Plot medians and raw min/max across repetitions. The table
starts with the requested number of keys. Insert adds that many unique
keys, and erase uses an approximately 80% erase, 20% lookup trace of the
same length. Mixed uses 70% lookups, 15% inserts and 15% erases at the
default operation count. The extra hot-stripe mixed case directs about
90% of selections to stripe 0 and samples the entire domain otherwise.
Tail latency is a separate run that times one in 64 operations; its
samples include timer overhead. Throughput has one wall clock for the run.

## Collect optional hardware counters

    perf list | grep -iE 'llc|cache'
    mkdir -p data/perf
    for lock in global striped; do
        for pattern in uniform hot; do
            for seed in 17 29 43; do
                A4_THROUGHPUT_ONLY=1 taskset -c "$CPUS" perf stat -x, \
                    -e cycles,instructions,LLC-loads,LLC-load-misses,context-switches \
                    -o "data/perf/$(printf '%s-%s-%s.csv' "$lock" "$pattern" "$seed")" \
                    -- ./bench bench "$lock" mixed "$pattern" 100000 4 2000000 "$seed"
            done
        done
    done

If LLC events are unsupported, use available cache or software events
and describe what they count. If perf access is restricted, record the
limitation. The process-level counters include setup and thread creation;
latency sampling is disabled for these runs. The main timing CSV covers
only the parallel benchmark region and is the source for speedup.

The [plotting script](plot.py) renders figures through [concurrency_charts.py](concurrency_charts.py). The [mixed-workload comparison](plots/mixed-contention.png) puts uniform and hot-stripe access on matching axes for the largest table.

## Data interpretation

- Hypotheses: independent stripes improve uniform throughput, while a hot
  stripe restores contention. Compact counters perform worse when separate
  cores write the same coherence line. The counter test is isolated from
  hash-table timing.
- Invariants: one fixed bucket per key, a fixed lock mapping, unique keys
  under each bucket lock, and copied values at the API. Each operation
  acquires only one lock, so there is no multi-lock order to enforce. Table
  storage and locks outlive all worker threads.
- Contention appears on the global mutex and on the hot stripe. Cache-line
  ownership explains the gap between compact and padded counters. The same
  relaxed atomic increment runs once per loop in both conditions, and each
  worker owns a different counter.
- Speedup uses each design's one-worker throughput. The plot script reports
  an effective Amdahl serial fraction (P/speedup - 1)/(P - 1). Changing
  contention, allocation, and coherence overhead can violate the model's
  fixed serial-fraction assumption.
- Pitfall: returning a pointer to a vector element after releasing the
  bucket lock is unsafe, because a later erase or insert can invalidate it.
  This API copies the value while holding the lock used for mutations.
