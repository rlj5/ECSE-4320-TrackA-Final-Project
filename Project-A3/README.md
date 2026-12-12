# Project A3 — Approximate Membership Filters

This project implements a 512-bit blocked Bloom baseline, a static XOR
filter, and a dynamic Cuckoo filter. XOR and Cuckoo fingerprints are
bit-packed. It implements single-threaded benchmarks and records random
seeds, measured false positives, table bytes, construction time, lookup
throughput and tail latency, and Cuckoo update statistics.

## Completed run

See the [report](REPORT.md) for space versus accuracy, lookup throughput
and tail latency, and Cuckoo updates. The full run completed 102 lookup
configurations and 63 update trials. The [environment log](data/environment.txt)
records Ubuntu WSL2 and pinning to guest CPU 2. All 306 lookup rows are in
[data/lookup.csv](data/lookup.csv), and the 63 Cuckoo rows are in
[data/updates.csv](data/updates.csv). See the [run log](data/full-run.log)
and [plots](plots/) for the completed outputs.

A follow-up at 5,000,000 keys is in [data/large](data/large/) with
[plots](plots/large/). To reproduce it:

    taskset -c 2 python3 sweep.py --sizes 5000000 --output data/large
    python3 plot.py --data data/large --plots plots/large

## Build and check

    sudo apt update
    sudo apt install build-essential python3 python3-matplotlib python3-pil git util-linux unzip
    make
    ./bench selftest
    make bench-sanitize
    ./bench-sanitize selftest
    BENCH=./bench-sanitize python3 sweep.py --quick --output data/quick-sanitize
    python3 sweep.py --quick
    python3 plot.py --data data/quick --plots plots/quick

Use the optimized bench binary for reported timings. The sanitizer pass
checks field packing, static and dynamic membership, deletion, and
rollback after an insertion fails.

## Record the environment and run

    mkdir -p data
    {
        uname -a
        cat /etc/os-release
        lscpu
        taskset -pc $$
        g++ --version
        make -B -n bench
        grep -H . /sys/devices/system/cpu/cpufreq/policy*/scaling_governor 2>/dev/null || true
    } > data/environment.txt
    taskset -c 2 python3 sweep.py --sizes 100000 1000000 --seeds 17 29 43 \
        --negatives 1000000 --queries 500000 --update-slots 1000000 \
        --update-batch 4096
    python3 plot.py

Capture the CPU you used, SMT state, compiler flags, governor, and exact
measurement commands. Run on an idle machine. The submitted run used guest CPU 2. On another machine, prefix the sweep
with taskset -c followed by one allowed CPU ID. Add 5000000 or 10000000
to --sizes if memory and runtime allow. Construction of the XOR table
uses temporary storage beyond the final lookup-table size.

A single case can be run with these argument orders:

    ./bench lookup xor 1000000 12 0 1000000 500000 17
    ./bench updates 1000000 12 0.94 4096 17

Lookup takes filter name, set size, width setting, hash count (Bloom only;
use zero otherwise), FPR negative query count, mixed workload length, seed.
The update case takes requested minimum capacity, fingerprint bits, target
starting occupancy, batch size, and seed. Cuckoo rounds to a power-of-two
bucket count and reports actual capacity. The update script stops prefill
after 4096 failed attempts and reports achieved occupancy.

The [plotting script](plot.py) renders figures through [filter_charts.py](filter_charts.py). The [lookup comparison](plots/lookup-fpr-ceiling.png) puts both sizes on shared axes at the 1% false-positive ceiling.

## Reproduce the Bloom false-positive check

From the project folder, run the independent replay against the completed full-run CSV. It uses NumPy (the Ubuntu package is python3-numpy) and reconstructs the probes from the saved seeds. It checks the false-positive counts and reports how many queries matched an inserted key's probe sequence in the same block. This check produces no benchmark timings.

    python3 check_bloom_fpr.py data/lookup.csv

## Data interpretation

- Hypothesis: wider fingerprints reduce false positives, Bloom lookups may
  return sooner on negatives, and high Cuckoo occupancy increases
  displacement work and eventually lowers successful insert throughput.
- Measured FPR uses disjoint nonmember keys. Key IDs for inserted keys,
  FPR negatives, and mixed-workload negatives are disjoint before hashing.
  The key generator is a permutation over 64-bit inputs. The test harness
  keeps the exact positive set for validation only.
- targets.csv lists the smallest tested setting meeting FPR targets of 5%,
  1%, and 0.1%. It is selected from the same observed results, so confirming
  tuned choices needs held-out seeds. For zero false positives in a finite
  sample, 3/N is an approximate one-sided upper limit, shown as a hollow
  marker.
- Bits per entry counts allocated lookup table storage, including padded
  buckets and unoccupied slots, divided by the number of admitted keys. It
  excludes object headers, the exact test ledger, and temporary build
  storage. Bloom width is the requested bits-per-key budget; the other
  widths are fingerprint sizes.
- Lookup plots show throughput and sampled p95/p99 for 0%, 50%, and 90%
  negatives. The FPR-ceiling figures use the smallest tested table per
  filter meeting the 1% ceiling. Throughput uses one clock around the whole
  batch. A separate tail-latency pass times every 32nd lookup, so short
  samples include timing overhead.
- Update plots show successful inserts, deletes of known members, insert
  failures, and kicks per attempt against achieved occupancy, with a
  128-kick cap. Delete measurements cover keys admitted in that load point's
  insert batch, so there are fewer keys to time at high load.
- Pitfall: an insertion that evicts an item and then gives up can silently
  lose a prior member. The self-test forces a failure on a full tiny filter,
  verifies all prior keys, and checks that deletion works.
