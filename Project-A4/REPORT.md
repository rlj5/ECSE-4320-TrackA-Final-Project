# Project A4 — Concurrent Hash Tables and Memory Coherence

ECSE 4320 Advanced Computer Systems

## Research questions and hypotheses

How do one global mutex and 64 striped mutexes affect throughput and tail latency in the same concurrent hash table? Does a workload concentrated on one stripe remove the scaling benefit? Can separate counters contend when they share a cache line?

I expected striped locks to improve throughput and tail latency for uniformly distributed work by allowing unrelated buckets to proceed independently. With one worker, I expected less benefit because there are no other lock holders. I expected concentrating work on one stripe to restore much of the contention, and compact counters to lose throughput as more workers modify counters on the same cache line.

## Hash table and synchronization

Both versions store 64-bit integer keys and values in a fixed array of buckets, with a vector of entries per bucket. A key's hash selects one bucket. A bucket always maps to the same mutex. With one lock, every bucket maps to the global mutex. With 64 stripes, the bucket index modulo 64 selects its mutex. The bucket structure, operations, and hash are otherwise the same.

| Operation | Semantics and invariant |
|---|---|
| Insert | Under the bucket's lock, look for the key and append only if absent. This preserves one entry per key. |
| Find | Under the same lock, return a copy of the value or an empty result. |
| Erase | Under the lock, replace the matched entry with the last one and remove the last element. Return whether a key was erased. |

Every operation takes exactly one lock, so there is no cross-lock ordering or nested acquisition. Bucket storage is fixed for the lifetime of the table. Individual bucket vectors can grow or move entries while protected by their lock. The table and locks outlive all workers. [Hash table implementation](hash_table.hpp)

## Measurement method and correctness

| Item | Full-run setting |
|---|---|
| Hardware | Dell Inspiron 14 5425, AMD Ryzen 7 5825U, 8 physical cores and 16 logical threads exposed, 64-byte coherence line |
| Environment | Ubuntu 26.04.1 LTS on WSL2, kernel 6.18.58.1-microsoft-standard-WSL2, GCC 15.2.0, Python 3.14.4 |
| Build | C++20, -O3, -g, -march=native, -pthread, and A4_LINE_SIZE=64 for performance measurements |
| Worker placement | 1, 2, 4, and 8 workers assigned in ascending order to guest CPU IDs 0, 2, 4, 6, 8, 10, 12, and 14, one ID per exposed core |
| Datasets and repetitions | 10,000, 100,000, and 1,000,000 initial keys, three runs per condition with seeds 17, 29, and 43, and randomized configuration order |
| Counters and frequency | The environment logged perf and the CPU governor as unavailable. Cycles and LLC/coherence events were not collected. Host scheduling and operating frequency were not measured. |

The lookup-only trace queries present keys. Insert-only adds new keys. The erase-heavy trace uses approximately 80% erases and 20% lookups. The mixed trace uses 70% lookups, 15% inserts, and 15% erases. The hot mixed variant chooses keys from stripe 0 about 90% of the time. Lookup and mixed each run 300,000 operations. Insert and erase-heavy run a trace whose length equals the initial key count. The two lock designs use the same trace at a given worker count and seed. Across worker counts the operation mix and count stay fixed, while per-worker trace generation can change the exact sequence of keys. A barrier starts the timed parallel phase after workers are pinned. Throughput is total attempted operations divided by that phase's elapsed time. A separate run times one in 64 operations, and the figures report the median p95 and p99 over the three repetitions. The samples include timing overhead. The full sweep completed **360 table trials and 24 counter trials**. [Environment](data/environment.txt) · [Full run](data/full-run.log) · [Table trials](data/table.csv) · [Counter trials](data/sharing.csv)

The optimized randomized stress checks passed for both locks at one and eight workers over all three seeds, with 25,000 operations per worker in each phase. For disjoint keys, the test checked every operation result and the complete final state against sequential references. For contended shared keys, it checked observed values and reconciled successful inserts and deletes with final membership. The shared-key check does not establish linearizability for every possible history.

**ThreadSanitizer** completed six logged runs: both lock designs at four workers, with 20,000 operations per worker and seeds 17, 29, and 43. All reported “Stress passed,” with no race diagnostics in the log. Every counter trial also checked that each worker's final counter equaled its iteration count. [Randomized stress results](data/stress.txt) · [ThreadSanitizer log](data/race-check.log) · [Benchmark source](bench.cpp)

## Lock throughput and tail latency

Eight-worker medians below are **global / striped** in million attempted operations per second. The figures and summary show the full 1-, 2-, 4-, and 8-worker sweeps.

| Workload | 10,000 initial keys | 100,000 initial keys | 1,000,000 initial keys |
|---|---:|---:|---:|
| Lookup-only | 6.70 / 44.34 | 4.23 / 20.51 | 1.44 / 10.50 |
| Insert-only | 2.33 / 6.44 | 1.38 / 7.82 | 1.01 / 6.31 |
| Erase-heavy | 7.83 / 19.31 | 2.39 / 20.42 | 1.49 / 9.43 |
| Mixed, uniform | 5.92 / 30.96 | 2.03 / 24.87 | 1.51 / 11.22 |
| Mixed, hot stripe | 5.26 / 8.45 | 4.24 / 6.37 | 2.11 / 3.05 |

For the **one-million-key uniform mixed** case, the global design fell from **6.07 to 1.51 Mops/s** between one and eight workers. Striping rose from **5.39 to 11.22 Mops/s**, a **2.08×** speedup relative to its own one-worker baseline and **7.45×** the global lock's eight-worker throughput. The one-worker result shows the tradeoff: under this workload, the global version was faster with no competing workers. At eight workers the striped result ranged from **8.64 to 13.66 Mops/s** across the three repetitions.

At one million keys and eight workers, uniform mixed p95 fell from **17.384 to 1.173 µs** with striping, and p99 fell from **58.837 to 1.994 µs**. With the hot stripe, the striped design achieved **3.05 Mops/s**, a **1.44×** advantage over the global lock at the same worker count. Its p95 and p99 increased to **7.705 and 16.072 µs** relative to the uniform case. Requests targeting the same stripe queue on the same mutex, leaving other stripes underused. The hot workload also changes key locality, so the change cannot be attributed solely to lock waiting. [Full throughput, speedup, and latency summary](data/table-summary.csv)

![Global and striped lock throughput, speedup, p95 and p99 for uniform and hot-stripe access](plots/mixed-contention.png)

*Figure 1. Both workloads start with one million keys. Matching scales let you compare each column across the two workloads. Throughput shading spans the minimum and maximum from three runs. The dashed line marks each lock's one-worker baseline.*

For the 10,000-key insert-only and erase-heavy traces, each trial has only **157–160 latency samples**. With that sample count, the nearest-rank p99 is the second-highest timed operation. For example, the eight-worker global-lock insert p99 ranged from **20.8 to 202.2 µs** across seeds. Treat these small-trace p99s as exploratory. The 300,000-operation mixed traces yield roughly 4,700 latency samples per trial. [Raw latency sample counts and percentiles](data/table.csv)

### Amdahl's Law and contention

Amdahl's fixed-work model gives speedup S(P) = 1 / [f + (1 − f)/P], where P is worker count and f is a constant serial fraction. Inverting it gives an effective f = (P/S(P) − 1)/(P − 1). For the one-million-key uniform mixed workload with striping, S(8) was **2.08×**, which yields an effective f of **0.406**. The two-worker measurement implies approximately **0.19**, so a single fixed fraction does not explain the scaling curve. The model's assumptions omit contention, changing cache locality, and scheduling overhead. For the global lock, S(8) was **0.248×**, giving an out-of-range effective f of **4.46**. A fixed serial fraction cannot explain throughput below the one-worker result. The shared lock serializes operations, and multiple contenders can add lock waiting and cache-line ownership transfers as workers take turns acquiring it.

Striped locks permit independent buckets to proceed in parallel, but workers still share the LLC and memory path. Allocation in insert-heavy cases and the bucket access pattern can also limit scaling. These are plausible mechanisms. The run did not count lock transfers, LLC misses, or cycles directly.

Eyerman and Eeckhout extend Amdahl's Law to account for contended critical sections. The observed striping advantage of **7.45×** with uniform keys and **1.44×** with a hot stripe fits that mechanism. The amount of contention depends on how frequently workers need the same lock and how long they hold it. [Modeling Critical Sections in Amdahl's Law](https://course.ece.cmu.edu/~ece740/f13/lib/exe/fetch.php?media=eyerman_critsectamdahl.pdf)

## False sharing

Each worker owns one lock-free 64-bit atomic counter and executes one million relaxed increments. The compact counters are adjacent in a 64-byte-aligned array, so the eight active counters share one cache line. Padding places active counters on separate 64-byte lines. Timing and increment operations are otherwise identical.

| Workers | Compact (million increments/s) | Padded (million increments/s) | Padded / compact |
|---:|---:|---:|---:|
| 1 | 468.43 | 459.27 | 0.98× |
| 2 | 110.34 | 887.59 | 8.04× |
| 4 | 74.32 | 1,550.03 | 20.86× |
| 8 | 70.73 | 1,756.32 | 24.83× |

Padding offered little benefit with one worker, yet at eight workers it improved median throughput by **24.83×**. A relaxed atomic increment still writes its cache line. In the compact layout, workers updating different logical counters repeatedly compete for ownership of that line. Padding removes that shared line while preserving the same per-worker operation. At eight workers, compact throughput ranged from **69.03 to 76.93** million increments/s and padded throughput ranged from **1,654.20 to 3,311.55**, so the layouts separated despite substantial variation in the padded trials. This isolated test demonstrates the effect of the layout. It does not measure false sharing between the hash table's mutexes. [Counter summary](data/sharing-summary.csv)

![Compact and padded atomic counter throughput](plots/false-sharing.png)

*Figure 2. Median increment rate for compact and padded counters. Whiskers show the minimum and maximum from three runs per condition.*


The Linux kernel guide describes cache-line contention when different cores access independent fields on the same line and at least one core writes. Here, every compact update writes to the same line, so the microbenchmark intentionally concentrates that traffic. Even the slowest padded eight-worker trial exceeded the fastest compact trial by about **21.5x**. The direction agrees with the documented mechanism. The ratio describes this tight atomic-increment workload. [Linux kernel false-sharing guide](https://kernel.org/doc/html/latest/kernel-hacking/false-sharing.html) | [Intel VTune false-sharing tutorial](https://cdrdv2-public.intel.com/671363/vtune-tutorial-linux-identifying-false-sharing.pdf)

## Negative and failure cases

- **Striping does not help with one worker.** For uniform mixed work at one million keys, the global mutex reached 6.07 Mops/s and the striped table 5.39 Mops/s.
- **A hot stripe removes most of the benefit.** At eight workers the striped advantage fell from 7.45× to 1.44×, and striped p99 rose from 1.994 to 16.072 µs.
- **More workers can reduce throughput.** The global design fell from 6.07 to 1.51 Mops/s between one and eight workers.
- **Small-trace tail latency is unreliable.** The 10,000-key insert and erase traces have only 157–160 latency samples, so their p99 values are exploratory.

## Pitfall: returning a reference into a locked bucket

Returning a pointer or reference into a bucket from find would extend access beyond the mutex lifetime. Another worker could grow the vector during insert, or move and destroy entries during erase, making the reference invalid. This implementation copies the value under the bucket lock so the caller never holds an alias into mutable bucket storage.

## Reproducibility

The [README](README.md) records the build, race-check, benchmark, and plotting commands. The project includes source, environment and race-check logs, raw timings, processed summaries, and figures.

The [plot directory](plots/) contains all five workloads at each of the three table sizes. At each size, the uniform and hot-stripe mixed plots use matching axes.

## AI use

Claude was used to plan the outline of the report, format the wording of the markdown files, brainstorm on ideas to start this project, organize up the scripts, and automatically generate the graphs from the data. Gemini was used for general questions on the topic and for debugging. I ran the project's experiments myself on my laptop, from my own terminal.

## Conclusion

At eight workers and one million initial keys, striping produced **7.45×** the global mutex's throughput on the uniform mixed workload. Concentrating most accesses on one stripe narrowed that advantage to **1.44×** and increased striped p99 from **1.994 to 16.072 µs**. Striping helps most when work actually spreads over independent locks. In the separate counter test, padding gave **24.83×** the compact layout's throughput at eight workers but little benefit with one worker. The measured changes support the contention and coherence explanations, with cycles and cache-transfer counts unavailable.
