# Project A3 — Approximate Membership Filters

ECSE 4320 Advanced Computer Systems

## Questions and hypotheses

Which filter uses the least table space at a given false-positive rate (FPR)? How does a negative-heavy workload affect lookup throughput and tail latency? How close to capacity can a Cuckoo filter run before updates become unreliable?

I expected wider fingerprints and more Bloom bits per key to reduce false positives. I expected the static XOR filter to use less space at comparable accuracy because it does not reserve slots for future inserts. I expected Bloom negatives to benefit from early termination, while XOR lookup would do similar work on members and nonmembers. I expected Cuckoo insertion throughput to fall near capacity as relocations became more frequent.

## Implementations and method

| Filter | Representation and API |
|---|---|
| Blocked Bloom | A key selects a cache-line-aligned 512-bit block. A starting position and odd stride generate bit positions within that block. Lookup can stop at the first clear bit. Supports insert and lookup. |
| XOR | Three hash-selected slots in disjoint segments store packed fingerprints. Construction peels keys whose slot has degree one, then assigns fingerprints in reverse order. Lookup XORs three slot values and compares the result to the key's fingerprint. The table is static after construction. |
| Cuckoo | Two candidate buckets per key, each containing four packed fingerprint slots. Insertion tries free slots and then relocates fingerprints, with a cap of 128 kicks. A failed insertion reverses its swaps. Supports insert, lookup, and deletion of known members. |

The Dell Inspiron 14 5425 ran Ubuntu 26.04.1 LTS in WSL2 on an AMD Ryzen 7 5825U. The benchmark was single-threaded and pinned to CPU 2 in the guest. GCC 15.2.0 built the measured binary with C++17, -O3, -march=native, -Wall, and -Wextra. Python 3.14.4 orchestrated the sweeps. The guest did not expose the frequency governor. Host scheduling and instantaneous frequency were outside the experiment's control. [Environment](data/environment.txt) · [Run log](data/full-run.log) · [Filter implementations](filters.hpp)

Each filter was tested with **100,000 and 1,000,000 keys** and seeds **17, 29, and 43**, with a [5,000,000-key follow-up](#larger-set-follow-up-5000000-keys). The accuracy test made one million queries against a disjoint nonmember set for each build. A 64-bit permutation generates keys from disjoint ID ranges for inserted keys, FPR negatives, and mixed-workload negatives. FPR is false positives divided by negative queries. The report pools three million negative queries per configuration across the seeds. The CSV repeats the same FPR count on the three workload rows for a build because the accuracy test is performed once.

Lookup batches contained 500,000 queries with 0%, 50%, or 90% negatives. Batch throughput uses elapsed time for the entire query stream. A separate pass times every 32nd lookup, yielding 15,625 latency samples per workload and seed. Reported throughput and percentile values are medians across the three seeds. The sampled p95 and p99 include timer overhead and can reflect guest and host scheduling. The full run completed **102 lookup configurations, 306 lookup workload rows, and 63 Cuckoo update trials**. [Raw lookup data](data/lookup.csv) · [Raw update data](data/updates.csv)

## Pitfall: a failed Cuckoo insert can drop a stored key (correctness and validation)

The full-run log reports that the self-tests passed. The tests cover packed-field round trips and neighboring fields, known-member lookup, deletion, rollback after a bounded insertion failure, and deletion when two keys share a fingerprint. The runner checked all inserted members for false negatives before measuring FPR. During update tests it checked the original and newly admitted keys, then verified that the original members remained after the delete batch.

A Cuckoo insertion can overwrite an occupied slot before it finds a destination for the displaced fingerprint. If it reaches the kick limit and simply returns failure, it may silently drop a previously stored fingerprint. The full-table test forces an insertion failure and then checks every earlier member. The implementation records displaced slots and restores them in reverse order. Deletion also requires an independently known member. Deleting solely because the filter said “present” could remove another key's fingerprint after a false positive. [Self-tests and update validation](bench.cpp) · [Rollback and deletion implementation](filters.hpp)

## Space versus false-positive rate

Bits per entry (BPE) is eight times the allocated lookup-table bytes divided by the number of stored keys. This includes empty slots and padding in the backing arrays. Object headers, the exact test ledger, and temporary build memory are excluded. Each entry below shows **BPE / measured FPR** for the smallest tested configuration that met the target at that size.

| Keys | Target FPR | Blocked Bloom | XOR | Cuckoo |
|---:|---:|---:|---:|---:|
| 100,000 | 5% | 8.00 / 2.597% | **6.50 / 3.138%** | 9.18 / 4.692% |
| 100,000 | 1% | 12.00 / 0.550% | **9.10 / 0.786%** | 13.11 / 0.596% |
| 100,000 | 0.1% | 24.00 / 0.0670% | **13.01 / 0.0972%** | 17.04 / 0.0729% |
| 1,000,000 | 5% | 8.00 / 2.584% | **6.50 / 3.132%** | 14.68 / 2.952% |
| 1,000,000 | 1% | 12.00 / 0.544% | **9.10 / 0.778%** | 20.97 / 0.368% |
| 1,000,000 | 0.1% | 24.00 / 0.0665% | **13.00 / 0.0961%** | 25.17 / 0.0925% |

XOR used the least table space at all three targets for both sizes. At one million keys and the 0.1% target, XOR used about **46% fewer bits per entry than blocked Bloom**. The measured 0.0961% comes from 2,883 false positives in three million negatives and is close to the target. The settings were selected from this sweep, so an independent validation run would give a stronger estimate for a tuned deployment.

Cuckoo's table used 131,072 slots at 100,000 keys and 2,097,152 slots at one million keys. Power-of-two bucket rounding therefore lowered lookup-test occupancy from about **76.3% to 47.7%**. At a fixed fingerprint width, the larger table used more bits per admitted key and returned fewer false positives. For example, the 12-bit configuration moved from **15.73 BPE and 0.1489% FPR** to **25.17 BPE and 0.0925% FPR**. Those results reflect the changed occupancy as well as the key count.

![Allocated bits per entry versus false-positive rate at one million keys](plots/space-1000000.png)

*Figure 1. Space versus measured FPR. Shape identifies the filter, and labels show fingerprint width or Bloom bits-per-key budget and hash count. See also the [100,000-key plot](plots/space-100000.png) and [target table](data/targets.csv).*

### Comparison with reference false-positive rates

| One-million-key configuration | Reference estimate | Observed FPR |
|---|---:|---:|
| XOR, 10-bit fingerprint | 0.09766% | 0.09610% |
| XOR, 12-bit fingerprint | 0.02441% | 0.02483% |
| Cuckoo, 12-bit fingerprint, 47.68% occupancy | 0.09316% | 0.09253% |
| Blocked Bloom, 24 bits per key, eight probes | 0.00417% for an ideal unblocked filter | 0.06650% |

The XOR values track the expected collision probability of 2 to the power of minus the fingerprint width. The paper uses about 1.23 cells per key plus constant overhead. This implementation allocates about 1.30, which gives roughly **13.00 bits per key** with 10-bit fingerprints. For Cuckoo, the comparison adjusts the paper's two-bucket collision approximation for the measured occupancy and the reserved zero fingerprint. [Graf and Lemire, XOR filters](https://arxiv.org/pdf/1912.08258) · [Fan et al., Cuckoo filters](https://www.cs.cmu.edu/~dga/papers/cuckoo-conext2014.pdf)

The ideal unblocked Bloom formula assumes independent probes spread across the whole table. This filter selects one 512-bit block and uses an odd stride to generate its probes. The [independent replay](check_bloom_fpr.py) reproduced all **1,995 false positives** at 24 bits per key, with **686**, **648**, and **661** across the three seeds. In **918 cases (46.0%)**, the query selected the same block and the complete probe sequence of an inserted key, in either order. Uneven load across blocks can also increase false positives. The measured rate is the relevant one for this implementation. [NIST analysis of the classic Bloom formula](https://www.nist.gov/publications/new-analysis-false-positive-rate-bloom-filter) · [Kaler, blocked Bloom measurements](https://tfk.mit.edu/pdf/bloom.pdf#page=10)

## Lookup throughput and latency

Each cell lists **million queries/s / p95 ns / p99 ns** at one million keys. This table uses 12 requested bits per key and six probes for Bloom, and 12-bit fingerprints for XOR and Cuckoo. Figure 2 uses the settings selected under the shared 1% FPR ceiling.

| Filter | 0% negative | 50% negative | 90% negative |
|---|---:|---:|---:|
| Blocked Bloom | 76.51 / 50 / 51 | 52.37 / 60 / 80 | 50.24 / 70 / 80 |
| XOR | 51.36 / 70 / 120 | 45.62 / 61 / 80 | 49.67 / 70 / 90 |
| Cuckoo | 35.15 / 90 / 110 | 28.35 / 90 / 130 | 27.54 / 80 / 110 |

The Bloom early-exit hypothesis did not predict this implementation's measured throughput. Bloom slowed by about **34%** from the all-member to the 90%-negative workload, and p99 increased from 51 to 80 ns. The input distributions differ as well as the hit rate: positive queries sample inserted keys with replacement, while negative keys come from a separate stream. The run did not measure cache misses or branch behavior, so it cannot determine which access or control-flow effects outweighed early exit. XOR's fixed three-slot query showed a smaller throughput change between the two endpoints. Cuckoo may check both buckets, and its larger lookup table may increase cache pressure.

A comparison at a shared **1% FPR ceiling**, using the smallest tested settings from the space sweep, changes the ordering at 90% negatives. At one million keys, the XOR 7-bit configuration achieved **53.82 M queries/s** at **0.778% FPR**, Bloom 12:6 achieved **50.24 M queries/s** at **0.544% FPR**, and Cuckoo 10-bit achieved **28.61 M queries/s** at **0.368% FPR**. These configurations all meet the same ceiling while using different space budgets and delivering different observed error rates. At 100,000 keys, the same three configurations achieved 72.05, 47.71, and 38.75 M queries/s, respectively, at 90% negatives.

At one million keys and setting 12, median build times were **14.05 ms** for Bloom, **301.55 ms** for XOR, and **29.03 ms** for Cuckoo. No XOR build retried a seed in this sweep. The inexpensive XOR lookup and compact final table come with a more expensive up-front build in this implementation. Cuckoo offers ongoing updates. XOR is suited to a fixed input set.

For the insert-capable filters, the setting-12 build medians correspond to bulk rates of about **71.2 million keys/s** for blocked Bloom and **34.4 million keys/s** for Cuckoo at one million keys, including table creation. The separate Cuckoo occupancy sweep measures updates after prefill. XOR has a construction phase for a fixed set and has no incremental update rate.

Graf and Lemire report that XOR filters can offer fast lookups with less space than Bloom or Cuckoo filters. At one million keys under the 1% ceiling, XOR used **9.10 bits/key**, compared with **12.00** for blocked Bloom and **20.97** for Cuckoo. XOR led at 50% and 90% negative queries, while blocked Bloom led on all-positive queries. Throughput and tail latency reflect each implementation's memory layout, query mix, and machine. The collision estimates in the preceding section provide a more direct numerical cross-check. [Graf and Lemire, XOR filters](https://arxiv.org/pdf/1912.08258)

![Lookup throughput and tail latency at both working-set sizes under a common 1% false-positive ceiling](plots/lookup-fpr-ceiling.png)

*Figure 2. The two key counts share throughput and latency scales. Each row starts with the achieved FPR for each filter. The separate [100,000-key](plots/lookup-100000.png) and [one-million-key](plots/lookup-1000000.png) setting-12 plots show the fixed-setting comparison in the table and all underlying values are in the [lookup summary](data/lookup-summary.csv).*

## Cuckoo updates and occupancy

The update sweep used **1,048,576 slots**, widths of 8, 12, and 16 bits, and seven target starting loads from 50% to 99%. Each trial prefilled the table, then attempted 4,096 additional insertions. The delete phase operated on keys admitted by that batch. Prefill stopped at 4,096 failures if it could not reach the target. The table below highlights the 12-bit setting. All rates and failure percentages are medians across three seeds.

| Target load | Achieved starting load | Insert attempts (M/s) | Successful inserts (M/s) | Known-member deletes (M/s) | Failed inserts | Kicks per attempt |
|---:|---:|---:|---:|---:|---:|---:|
| 50% | 50.00% | 22.398 | 22.398 | 36.61 | 0.00% | 0.03 |
| 90% | 90.00% | 4.912 | 4.912 | 30.62 | 0.00% | 4.99 |
| 94% | 94.00% | 1.727 | 1.719 | 30.47 | 0.32% | 17.10 |
| 97% | 97.00% | 0.427 | 0.236 | 32.14 | 43.55% | 79.43 |
| 99% | 97.06% | 0.399 | 0.215 | 32.14 | 45.97% | 81.50 |

At 97% starting load, the successful insertion rate for 12-bit fingerprints was about **95× lower** than at 50%. The high kick count shows increasing relocation work, and a large fraction of attempts failed despite the continuing attempt throughput. Across all three widths, the nominal 99% cases reached only **97.03%–97.07%** median initial occupancy before exhausting the prefill failure budget. The high-failure regime is specific to this bucket layout, hash strategy, kick cap, and workload. Deletion remained in the tens of millions per second because known-member deletes search candidate buckets without relocating a chain. At high occupancy, the timed delete batch contains fewer keys because fewer inserts were admitted.

![Cuckoo insertion, deletion, failures and kicks versus achieved starting occupancy](plots/cuckoo-updates.png)

*Figure 3. Cuckoo update results for all three widths. The x-axis uses achieved starting occupancy. Hollow markers show the medians for the 99% target, where prefill stopped at about 97%. See [all update medians](data/update-summary.csv).*

The Cuckoo filter paper reports about **95.5% occupancy** for its four-slot bucket design. The increase in kicks and failures between 94% and 97% in this experiment is consistent with that near-capacity behavior. The exact threshold depends on the insertion policy and workload. [Fan et al., Cuckoo filters](https://www.cs.cmu.edu/~dga/papers/cuckoo-conext2014.pdf)

## Larger-set follow-up: 5,000,000 keys

This follow-up checks how the results change as the filter tables grow toward the 16 MiB shared L3 capacity. The expected trend was lower lookup throughput and higher tail latency than at one million keys. It used the same settings, seeds, and query counts, giving **51 lookup configurations and 153 workload rows**, run separately from the main sweep with `--sizes 5000000`. [Raw lookups](data/large/lookup.csv) · [Lookup summary](data/large/lookup-summary.csv) · [Targets](data/large/targets.csv)

| Target FPR | Blocked Bloom | XOR | Cuckoo |
|---:|---:|---:|---:|
| 5% | 8.00 / 2.602% | **6.50 / 3.117%** | 11.74 / 3.686% |
| 1% | 12.00 / 0.552% | **9.10 / 0.780%** | 16.78 / 0.473% |
| 0.1% | 24.00 / 0.0683% | **13.00 / 0.0971%** | 21.81 / 0.0590% |

*Bits per entry / measured FPR for the smallest tested setting meeting each target.* XOR again used the least space. Cuckoo's bits per entry differ from the one-million-key values because power-of-two rounding gives a different occupancy (about 59.6% here).

![Space versus false-positive rate at five million keys](plots/large/space-5000000.png)

The next table uses the smallest settings meeting the 1% ceiling. Each cell is **million queries/s / p99 ns**.

| Filter | Keys | 0% negative | 50% negative | 90% negative |
|---|---:|---:|---:|---:|
| Blocked Bloom 12:6 | 1,000,000 | 76.51 / 51 | 52.37 / 80 | 50.24 / 80 |
| Blocked Bloom 12:6 | 5,000,000 | 44.14 / 130 | 35.60 / 160 | 46.40 / 160 |
| XOR, 7-bit | 1,000,000 | 60.54 / 70 | 60.09 / 71 | 53.82 / 90 |
| XOR, 7-bit | 5,000,000 | 53.42 / 71 | 55.61 / 70 | 58.69 / 60 |
| Cuckoo, 10-bit | 1,000,000 | 31.57 / 91 | 31.63 / 140 | 28.61 / 90 |
| Cuckoo, 10-bit | 5,000,000 | 25.41 / 191 | 26.37 / 171 | 26.91 / 180 |

The expectation held for blocked Bloom and Cuckoo, which lost throughput and had higher p99 latency in every workload. It did not hold uniformly for XOR: the 7-bit table was slower at 0% and 50% negatives but faster at 90%. These three tables occupy about 5.4 to 10.0 MiB, still below the nominal L3 capacity, so the changes cannot be attributed to the table alone exceeding L3. Cache and memory events were not measured. At the fixed setting of 12, XOR's throughput ranged from 15.52 to 35.48 million queries/s across the three workloads, which suggests noticeable run-to-run variation. XOR construction at the 1% setting took a median **1.59 s**, compared with 0.16 s for Cuckoo and 0.06 s for blocked Bloom.

![Lookup throughput and tail latency at five million keys under the 1% ceiling](plots/large/lookup-5000000-fpr-ceiling.png)

*Figure 4. Five-million-key lookups using the smallest tested setting per filter under the 1% false-positive ceiling.*

The same command also repeated the Cuckoo update sweep on the same 1,048,576-slot configuration. All 63 trials reproduced the accepted inserts, kicks, and prefill failures, but insert throughput was higher in the repeat, by a median **1.33×** (range 1.12× to 1.77×). Absolute rates therefore depend on the session, and small differences between separate runs should not be read as real effects. [Repeat update data](data/large/updates.csv)

## Negative and failure cases

- **Bloom early exit did not pay off.** At one million keys and setting 12, throughput fell from 76.51 to 50.24 million queries/s between the all-member and 90%-negative workloads, against the hypothesis.
- **Cuckoo breaks down near capacity.** At a 97% starting load with 12-bit fingerprints, 43.55% of insert attempts failed.
- **XOR is costly to build and cannot be updated.** At one million keys and setting 12, its median build took 301.55 ms, compared with 29.03 ms for Cuckoo.
- **Attempt throughput can mislead.** Near capacity, the insert attempt rate is much higher than the successful insert rate because failed attempts are counted.

## Reproducibility

The [README](README.md) records the commands to rerun the smoke test and full sweep, and to regenerate the figures. The project includes the source, self-test log, environment information, raw trials, summaries, and plots. 

## AI use

Claude was used to plan the outline of the report, format the wording of the markdown files, brainstorm on ideas to start this project, organize up the scripts, and automatically generate the graphs from the data. Gemini was used for general questions on the topic and for debugging. I ran the project's experiments myself on my laptop, from my own terminal.

## Conclusion

For a fixed key set, XOR used the least table space among the tested settings that met each false-positive target. At **one million keys** and a **0.1%** target, XOR used **13.00 bits per entry** with a measured FPR of **0.0961%**. Bloom led all-member lookup throughput at width setting 12, while XOR led the 90%-negative workload among the smallest tested configurations meeting the 1% ceiling. Cuckoo supported deletion but saw sharply higher insertion failures near **97% occupancy**. These results apply to the single-threaded setup. At five million keys, XOR still used the least space at every target, while blocked Bloom and Cuckoo lookups became slower. Concurrency was not implemented, so no thread-scaling experiment is included.
