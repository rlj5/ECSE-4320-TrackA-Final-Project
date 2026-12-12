# Project A2 — Dense vs. Sparse Matrix Multiplication

ECSE 4320 Advanced Computer Systems

## Research questions and hypotheses

At what density does CSR SpMM stop saving time compared with dense GEMM? How do nonzero structure, array layout, SIMD, and thread count affect the comparison? When does converting a dense input to CSR pay off?

I expected CSR to benefit at low density because it skips zeros in A. I expected clustering to affect reuse of rows of B and potentially shift the crossover. For the implemented loop order, I expected row-major B to favor SIMD because its inner-loop reads are contiguous. I expected threading to improve throughput with diminishing gains at higher thread counts. I also expected some one-shot multiplications to lose after conversion even when the CSR kernel itself was faster.

For the working-set sweep, the expected trend is lower achieved throughput once the active data exceed the shared cache and more accesses require main memory. The streaming triad provides a measured bandwidth reference for that regime.

## Implementation and method

The benchmark multiplies an M × K FP32 matrix A by a K × N FP32 matrix B. Dense GEMM visits every A entry. CSR SpMM stores row offsets, nonzero column indices, and values, then visits only the stored entries. Both use the same column-wise update of C within each row. A column tile splits the output row into segments. OpenMP statically assigns disjoint output rows to workers. Both kernels clear C inside the timed multiplication region. Dense-to-CSR conversion is measured separately, including allocation. Input construction, layout preparation, and output validation are outside the multiplication timer.

| Item | Full-run setting |
|---|---|
| Laptop and CPU | Dell Inspiron 14 5425, AMD Ryzen 7 5825U, eight physical cores, 16 logical threads |
| Software | Ubuntu 26.04.1 LTS under WSL2, kernel 6.18.58.1-microsoft-standard-WSL2, GCC 15.2.0, Python 3.14.4 |
| Build | C++17, -O3, -march=native, -fopenmp, and -ffp-contract=fast. The scalar build uses -fno-tree-vectorize. The SIMD build enables the OpenMP SIMD directive. GCC reports 32-byte and 16-byte vectorization in the shared update loop. |
| Thread placement | 1, 2, 4, and 8 threads in the scaling sweep. OpenMP uses cores as places, close binding, and dynamic teams disabled. WSL2 exposed CPUs 0–15. Host worker placement, frequency, and governor were not independently recorded. |
| Repetitions | Five per kernel and configuration. The runner shuffled configurations with seed 2026 and alternated the kernel execution order. Density cases use two input seeds, yielding ten timings per kernel, shape, density, and pattern. |
| Workload sizes | Density sweeps used (M, K, N) = (512, 512, 512) and (256, 1024, 384). The working-set sweep held M=128 and N=512 and varied K from 16 to 32,768. The layout sweep used tile widths 32, 128, and 512. |

The log confirms that all **109 configurations** completed. The raw CSV contains **1,090 multiplication timings** across the density, scaling, working-set, and layout sweeps. The triad bandwidth measurements are stored separately. [Environment](data/environment.txt) · [Run log](data/full-run.log) · [Raw trials](data/trials.csv) · [Compiler vectorization log](vectorization.txt)

### Correctness

The run log reports that the full reference checks passed. Before timing, the runner compared every output in small rectangular cases against an independent double-precision dot product. It exercised both builds, one and eight requested workers, two seeds, zero/partial/full density, both B layouts, and both nonzero patterns at partial density. Each timed kernel invocation also checked 32 sampled outputs. The converter checked the nonzero count and verified that repeated conversions produced identical row offsets, indices, and values. [Benchmark source](bench.cpp) · [Runner](sweep.py)

## SIMD and thread scaling

The scaling case used the 512 × 512 square matrices, uniform nonzeros at 9.96% actual density, row-major B, and tile width 128. Entries are median kernel times in milliseconds.

| Threads | Dense scalar | Dense SIMD | CSR scalar | CSR SIMD |
|---:|---:|---:|---:|---:|
| 1 | 105.440 | 25.883 | 9.337 | 2.570 |
| 2 | 42.210 | 9.502 | 6.336 | 0.901 |
| 4 | 41.603 | 8.287 | 4.201 | 0.806 |
| 8 | 19.544 | 4.060 | 1.951 | 0.438 |

| Speedup relative to the same kernel's scalar, one-thread baseline | Dense | CSR |
|---|---:|---:|
| SIMD only, one thread | 4.07× | 3.63× |
| Threading only, eight threads | 5.40× | 4.79× |
| SIMD and eight threads | 25.97× | 21.31× |

SIMD improved performance for both kernels, and eight threads reduced SIMD runtime further by about **6.38×** for dense and **5.86×** for CSR versus their own one-thread SIMD timings. Both gains fall short of linear eight-thread scaling. The dense scalar two- and four-thread medians were close, and their sample ranges overlapped. That part of the curve does not establish a clear two-to-four-thread gain. Worker overhead, locality, and WSL2 scheduling are possible contributors, but the experiment did not measure them separately.

The same eight-thread SIMD case appears in the scaling and layout sweeps with the same seed, square shape, 9.96% density, uniform pattern, row-major B, and tile width 128. Dense medians were **4.060 ms** in scaling and **5.031 ms** in layout, about **24%** apart. That comparison measures variation across separate invocations. Small differences of similar size warrant caution, particularly near the crossover. [Timing summary](data/summary.csv)

![Speedup by thread count for dense GEMM and CSR SpMM](plots/scaling.png)

*Figure 1. Each panel normalizes to its own single-thread scalar result. Dots are median speedups, and whiskers use each configuration's minimum and maximum time against the baseline median (five repetitions, a range and not a confidence interval). Median runtimes and sample ranges are in [summary.csv](data/summary.csv).*

## Density and nonzero structure

Both sweeps used eight threads, SIMD, row-major B, and tile width 128. Actual density comes from nnz(A) after rounding to an integer count per row. The first sweep started at 0.195% actual density for the square case and 0.098% for the rectangular case. CSR medians were lower at every sampled point through 50%, with roughly **1.82×–2.18×** kernel speedup at 50%. Dense medians were lower at 100%, the next sampled point.

The follow-up swept target densities of 50%, 60%, 70%, 80%, 90%, and 100% together. It covered both shapes, both patterns, and seeds 42 and 71, with five measurements per seed and kernel. The **480 recorded kernel timings** give ten measurements per kernel at each shape, pattern, and density. The table reports the follow-up medians.

| Shape (M × K × N) | Pattern | Dense / CSR at 90.04% (ms) | Dense / CSR at 100% (ms) |
|---|---|---:|---:|
| 512 × 512 × 512 | Uniform | 4.285 / 4.016 | 4.370 / 4.568 |
| 512 × 512 × 512 | Clustered | 4.150 / 4.005 | 4.151 / 4.402 |
| 256 × 1024 × 384 | Uniform | 3.623 / 3.105 | 3.516 / 3.767 |
| 256 × 1024 × 384 | Clustered | 3.491 / 3.443 | 4.008 / 4.406 |

CSR had lower kernel medians through **90.04% actual density** in the follow-up. Dense had lower medians at **100%** in all four cases. At full density CSR visits every entry of A and still traverses the column indices. The reversal brackets the sampled median crossover between **90.04% and 100%**. The runtime ranges overlapped in every case at both ends of the bracket. At 90.04%, CSR was faster in eight of ten paired timings for the square uniform case and nine of ten for the rectangular uniform case. In each clustered case it was faster in five of ten. The small clustered median differences at that density should be treated as tentative. [Follow-up raw trials](data/crossover/trials.csv) · [Follow-up summary](data/crossover/summary.csv)

A paired analysis separates the kernels more sharply than the overlapping ranges do. Each CSR timing is paired with the dense timing from the same shape, pattern, density, seed, and repetition, so slow stretches of the run affect both members of a pair. [Script](crossover_ci.py) · [Paired results](data/crossover/paired-ci.txt) · [Figure 2 below](plots/crossover/ratio-ci.png). Over the ten pairs per case, the median CSR/dense time ratio has a 95% bootstrap interval (10,000 resamples, seed 2026) that is below 1 at 80% density in all four cases, so CSR was faster there. At 100% the interval is above 1 for three cases (rectangular uniform 1.040–1.232, rectangular clustered 1.006–1.198, square clustered 1.026–1.073) and includes 1 for square uniform (0.974–1.125). At 90.04% the intervals for the two clustered cases include 1 (median ratios 0.990 and 0.993), so those cases are effectively a tie there. The uniform cases favor CSR at 90.04% (rectangular 0.761–0.935), and the square uniform interval just reaches 1 (0.929–1.000). The paired data therefore support a crossover between about 90% and 100% density, and they place it nearer 90% for clustered inputs than for uniform ones.

![Paired CSR to dense runtime ratio with 95% bootstrap intervals from 50% to 100% density](plots/crossover/ratio-ci.png)

*Figure 2. Median paired CSR/dense runtime ratio per shape and pattern, with 95% bootstrap intervals. Values below 1 mean CSR was faster.*

Clustering changed CSR times within the first sweep. For square matrices at 40.04% actual density, clustering reduced the median CSR time from **1.926 to 1.449 ms**. At 9.96% it increased the median from **0.377 to 0.502 ms**. Clustered rows can reuse a smaller set of B rows, and the timings show that the performance effect also depends on density.

![Kernel runtime between 50% and 100% nonzeros for both matrix shapes and both nonzero patterns](plots/crossover/density-crossover.png)

*Figure 3. The high-density follow-up on shared scales. The shaded band spans the two tested densities that bracket the reversal in kernel medians. The whiskers show the observed trial ranges. For the low-density behavior, see the original [square uniform](plots/density-512-512-512-uniform.png), [square clustered](plots/density-512-512-512-clustered.png), [rectangular uniform](plots/density-256-1024-384-uniform.png), and [rectangular clustered](plots/density-256-1024-384-clustered.png) sweeps.*

Wilkinson, Cheshmi, and Dehnavi measured an average **2.65x** speedup over dense multiplication with a specialized sparse kernel on neural-network matrices at **5% to 40% density**. Their result supports the advantage of skipping zeros in that range. This benchmark uses its own dense and CSR loops on synthetic inputs. Its high-density crossover depends on how the loops reuse B and on the overhead of reading CSR indices. The published results cover the sparse regime, well below the high-density crossover measured here. [Sparse register tiling study](https://www.cs.toronto.edu/~mmehride/papers/Reg-Tiling.pdf)

## Working set, layout, and tiling

In the eight-thread working-set sweep, the estimated dense footprint grew from **0.29 MiB** at K=16 to **80.25 MiB** at K=32,768. CSR grew from **0.28 to 67.45 MiB**. The recorded cache topology includes 32 KiB L1 data and 512 KiB L2 per core, and 16 MiB of shared L3. The footprints refer to the whole active matrix set, so the per-core and shared cache capacities are reference points. They do not establish where each worker's accesses were served.

Dense throughput reached **62.44 GFLOP/s** at a 0.56 MiB footprint and fell to **19.73 GFLOP/s** at 80.25 MiB. CSR achieved **47.83 GFLOP/s** at 1.30 MiB and **10.07 GFLOP/s** at 67.45 MiB. Throughput did not decline monotonically. At larger sizes, reduced reuse within cache and additional traffic are plausible contributors to the drop. The timings cannot isolate memory bandwidth from cache access, loop overhead, or scheduling effects.

For example, the dense footprint crossed the 16 MiB L3 reference between 5.25 and 20.25 MiB, while throughput rose from 20.51 to 29.51 GFLOP/s over those points and fell at the next size. The sweep spans cache-sized and larger footprints, but the nonmonotonic change leaves no evidence of a single sharp transition at the advertised cache capacity.

![Achieved throughput across the working-set sweep](plots/working-set.png)

*Figure 4. Eight-thread SIMD throughput versus modeled active matrix footprint. The dashed line marks the nominal 16 MiB shared L3 capacity for context. Whiskers span the minimum to maximum of the five timings.*

Here A is M by K, B is K by N, and C is M by N. Row-major and column-major refer to the order of elements of B in memory. Tile width is the number of output columns of C processed together by each worker for an output row. At tile width 128, switching B from row-major to column-major increased the dense median from **5.031 to 60.990 ms** and the CSR median from **0.519 to 6.600 ms**, penalties of about **12.1×** and **12.7×**. In this loop, increasing the output column index reads contiguous elements of row-major B. With column-major B, that same index advances by K floats. At width 512, the fastest tested row-major tile gave **2.391 ms** for dense and **0.328 ms** for CSR. The same width gave the slowest column-major result for each kernel. Wider output tiles can reduce repeated traversal of a dense A row or its CSR entries, while the strided B layout limits the benefit.

![Median runtime by B layout and output tile width](plots/layout.png)

*Figure 5. Layout and tiling at 9.96% actual density for square matrices and eight threads. The panels share a logarithmic runtime scale, and the x-axis marks the three tested tile widths. Whiskers span the minimum to maximum of the repeated timings.*

## Roofline

Dense performs a modeled 2MKN FLOP and CSR performs 2N × nnz(A) FLOP. Arithmetic intensity divides those operation counts by the active array footprint. The dense denominator is 4(MK + KN + MN) bytes. The CSR denominator adds 8 × nnz(A) + 4(M + 1) bytes for values, column indices, and row offsets to the shared B and C footprint of 4(KN + MN) bytes. These are unique footprint estimates. They omit repeated cache-line transfers and write allocation.

The streaming triad used three arrays occupying **192 MiB** together and counts 12 nominal bytes per element. Median bandwidth was **13.51 GB/s at one thread** and **15.15 GB/s at eight**, about **1.12x** higher. With five repetitions each, the ranges overlap (13.19–13.77 GB/s at one thread, 12.81–15.88 GB/s at eight), so the data do not show that eight threads sustain more bandwidth than one. A rerun with 30 repetitions per thread count (in a separate session, [raw data](data/rerun/bandwidth30.csv)) gave medians of **15.59, 18.59, 16.30, and 15.55 GB/s** at 1, 2, 4, and 8 threads. Eight threads did not exceed one thread, so the original 1.12× difference was not reproduced. The rerun's eight-thread median is within 3% of the 15.15 GB/s used for the roofline slope. The highest rerun median, at two threads, is 23% above that slope. The nominal eight-core compute ceiling is **512 GFLOP/s**, based on 8 cores x 2.0 GHz base clock x 8 FP32 lanes x 2 vector FMAs per cycle x 2 FLOP per lane per FMA. AMD specifies the core count and base clock, and the measured register-only throughput on Zen 3 is one 256-bit FMA per 0.5 cycles. The estimated knee is **33.79 FLOP/byte**. [Bandwidth trials](data/bandwidth.csv) | [AMD CPU specifications](https://www.amd.com/en/support/downloads/drivers.html/processors/ryzen/ryzen-5000-series/amd-ryzen-7-5825u.html) | [uops.info Zen 3 FMA throughput](https://uops.info/html-instr/VFMADD231PS_YMM_YMM_YMM.html)

Each triad array occupied **64 MiB**, four times the reported **16 MiB** shared L3. That meets STREAM's array-size rule of thumb for measuring main-memory bandwidth. At DDR4-3200, a 64-bit channel has a theoretical transfer rate of **25.6 GB/s**, or **51.2 GB/s** for two active channels. The run log did not record the active memory channels or DRAM traffic. The local **15.15 GB/s** is a sustained rate based on the bytes the triad specifies, and it supplies the slope for this experiment. [STREAM reference](https://www.cs.virginia.edu/stream/ref.html) | [AMD memory specifications](https://www.amd.com/en/support/downloads/drivers.html/processors/ryzen/ryzen-5000-series/amd-ryzen-7-5825u.html)

| Eight-thread working-set example | Intensity (FLOP/byte) | Achieved (GFLOP/s) | Modeled ceiling (GFLOP/s) |
|---|---:|---:|---:|
| Dense, K=32,768 | 51.04 | 19.73 | 512.00 |
| CSR, K=32,768 | 6.07 | 10.07 | 92.01 |
| CSR, K=16 | 0.88 | 46.14 | 13.35 |

The largest CSR case falls on the model's bandwidth side, but its achieved rate is well below the ceiling. This leaves room for extra traffic, poorer reuse, and instruction overhead. The largest dense case sits to the right of the knee in the footprint model while achieving about **3.9%** of nominal compute peak. That position alone does not establish that the kernel is compute-bound. The original Roofline model defines intensity using bytes transferred to and from main memory. This plot substitutes calculated array footprint for that traffic. Small CSR cases can therefore appear above the large-array DRAM line when the workload reuses data in cache. [Williams, Waterman, and Patterson, Roofline](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2008/Archive/EECS-2008-134.pdf) The roofline uses measured streaming bandwidth for the sloped segment and estimated compute throughput for the horizontal segment.

![Measured throughput against the nominal compute ceiling and measured triad bandwidth](plots/roofline.png)

*Figure 6. Roofline for the density and working-set sweeps at eight threads. Each dot shows one kernel and configuration. Both axes are logarithmic. The sloped segment uses the measured triad bandwidth, and the horizontal segment is the estimated compute ceiling.*

## Reference BLAS context

The brief allows a reference BLAS for performance context. I timed OpenBLAS `sgemm` with a small wrapper ([bench_blas.cpp](bench_blas.cpp)) that checks 32 outputs against a double-precision dot product, using 15 repetitions per case at 1, 2, 4, and 8 threads ([raw trials](data/blas/trials.csv)). BLAS timing is independent of A's density, so it provides one dense reference per shape. [Analysis script](analyze_rerun.py) · [Summary](data/rerun/summary.txt)

| Shape (M × K × N) | 1 thread | 2 threads | 4 threads | 8 threads |
|---|---:|---:|---:|---:|
| 512 × 512 × 512 | 119.0 | 211.7 | 375.7 | 374.3 |
| 256 × 1024 × 384 | 116.9 | 210.1 | 352.5 | 350.4 |
| 128 × 32768 × 512 | 104.9 | 187.4 | 314.4 | 332.9 |

*Median OpenBLAS throughput in GFLOP/s.* BLAS did not scale from four to eight threads. The cause was not measured. Its 375.7 GFLOP/s at 512 × 512 × 512 is about 73% of the nominal 512 GFLOP/s ceiling, so that ceiling is a plausible estimate for this machine.

![Median kernel time for the project's dense kernel, OpenBLAS, and the project's CSR kernel at 9.96% density](plots/blas-context.png)

*Figure 7. 512 × 512 × 512 at 9.96% density. BLAS comes from a separate invocation, and the project kernels from the full sweep.*

At 9.96% density, the project's dense SIMD kernel took 25.88 ms at one thread and 4.06 ms at eight, against 2.26 ms and 0.72 ms for BLAS, so BLAS was **11.5×** and **5.7×** faster. At one thread, the project's CSR kernel (2.57 ms) was already slower than BLAS dense at this density. At eight threads it was faster (0.44 ms against 0.72 ms). For the largest working-set shape (128 × 32768 × 512), BLAS reached 332.9 GFLOP/s where the project's dense kernel reached 19.73. BLAS reached that rate on the same 80 MiB of data, so the project's low rate reflects its loop's reuse pattern and not a bandwidth limit on that footprint.

Using the project's eight-thread uniform CSR medians and interpolating on log axes between sampled densities, CSR matches BLAS dense time at about **18.6%** density for 512 × 512 × 512 and **16.6%** for 256 × 1024 × 384. Using the fastest and slowest of the 15 BLAS repetitions instead of the median gives 15.9%–27.4% and 14.1%–20.0%. These are estimates from interpolation, the BLAS and CSR timings came from separate invocations, and invocation-to-invocation variation is large (see the measurement limits above). The single-thread break-even is lower. A linear-in-nonzeros extrapolation from the one 9.96% point suggests about 9%, which I did not measure. The conclusion is that CSR's advantage over a tuned dense baseline holds only below about 17%–19% density at eight threads (14%–27% across BLAS repetitions), much lower than the 90%–100% reversal against the project's own dense loop.

## Pitfall: ignoring conversion cost (AI-resilience checkpoint)

An apparently optimized choice is to use CSR whenever its multiplication kernel is faster. In the **50% uniform square case**, the CSR kernel took **2.373 ms** versus **4.931 ms** for dense. Conversion added **2.708 ms**, giving a **5.081 ms** first-call estimate and reversing the result. For q multiplications that reuse the same A, CSR wins when T_convert + q × T_CSR is less than q × T_dense. The observed medians predict a win starting at **two multiplies** for this case. The 50% uniform rectangular case also needs two. Both clustered 50% cases break even on the first multiply at the observed medians. At 100%, the CSR kernel median exceeds the dense median in every shape and pattern, so conversion cost cannot be recovered under the model. [Conversion and amortization data](data/amortization.csv)


For both uniform cases, the first-call estimate based on the separate conversion and kernel medians switched from favoring CSR to favoring dense between about **40.04% and 50% actual density**. The kernel-only medians reversed at a higher density. At the sampled 50% point, the estimated first-call total still favored CSR in both clustered cases. The conversion cost therefore changes both the practical crossover and the value of reusing A.

The follow-up reproduced the estimated first-call split between uniform and clustered inputs at 50%. From 59.96% through 100% actual density, dense had the lower first-call estimate in every follow-up case. At 90.04%, CSR's lower kernel medians would pay back conversion after **6 to 58 multiplies**, depending on shape and pattern. The larger estimates are particularly sensitive to the small runtime differences there. [Follow-up conversion and amortization data](data/crossover/amortization.csv)

## Negative and failure cases, and limitations

**Dense baseline.** The project's dense kernel is a straightforward loop with output-column tiling. It has no register blocking, no tiling over M or K, and no packing. Its best throughput in the working-set sweep is **62.44 GFLOP/s**. Its best in any sweep is **112.24 GFLOP/s** (tile width 512), about **22%** of the nominal 512 GFLOP/s ceiling. The 90%–100% crossover therefore describes this pair of loops, which share the same access pattern for B. The reference BLAS run below shows how large the gap is: OpenBLAS ran the same 512 × 512 × 512 multiply **5.7×** faster at eight threads and **11.5×** faster at one thread. Those ratios use tile width 128. At width 512 the project's dense kernel took 2.39 ms, so the eight-thread gap is about **3.3×**. Against the BLAS baseline the eight-thread break-even density falls to about 17%–19% (14%–27% across BLAS repetitions).

**Cases where the technique does not help or misleads.** These are the failure cases found in the data.

1. CSR's faster kernel loses once conversion is included for one-shot multiplies. At 50% uniform square, CSR's kernel took 2.373 ms against 4.931 ms for dense, but conversion added 2.708 ms and reversed the result.
2. Above about 90% density CSR is not faster, and at 100% it is slower in every case, because it still visits every entry and reads column indices on top of that.
3. A column-major B layout slowed dense by about 12.1× and CSR by about 12.7× at tile width 128, which erased the benefit of SIMD in this loop.
4. Clustering helped CSR at 40.04% density (1.926 to 1.449 ms) and hurt it at 9.96% (0.377 to 0.502 ms), so a structure heuristic that works at one density does not carry to another.
5. Dense scalar scaling stalled from two to four threads (42.2 ms to 41.6 ms), and the sample ranges overlapped.
6. The project's own dense loop is a weak baseline. A tuned BLAS beats it by 5.7×–17× at tile width 128, so "CSR wins up to 90% density" is true only against that loop (see the reference BLAS section).

**Hypotheses and outcomes.**

| Expectation | Outcome |
|---|---|
| CSR benefits at low density | Supported. CSR medians were lower at every sampled density through 50%. |
| Clustering shifts the crossover | Mixed. At 90.04% the clustered CSR/dense ratio sits nearer 1 than the uniform ratio, but the effect on CSR runtime changes sign with density. |
| Row-major B favors SIMD | Supported (12.1× and 12.7× penalties for column-major). |
| Threading helps with diminishing gains | Partly supported. Eight threads gave 5.86×–6.38× over one SIMD thread, and dense scalar was flat from two to four threads. |
| Some one-shot multiplies lose after conversion | Supported at 50% uniform. |
| Throughput falls once data exceed the shared cache | Partly supported. The fall is real but nonmonotonic, with no sharp step at 16 MiB. |

**Measurement limits.** Scaling, working-set, and layout points have five samples each. Figures 1, 4, and 5 show whiskers spanning the minimum to maximum of those samples, which is a range and not a confidence interval. The full values are in [summary.csv](data/summary.csv). The same eight-thread case differed by about 24% between two invocations. Ten further invocations of that case ([raw data](data/rerun/same-case.txt), [summary](data/rerun/summary.txt)) gave per-invocation dense medians of **2.51–4.43 ms** (1.76×) and CSR medians of **0.242–0.378 ms** (1.56×), and the dense/CSR ratio ranged from 7.5 to 13.3. Differences much smaller than this are not reliable across invocations. Pairing the kernels within a run removes drift shared by both, but not all of this variation. The cause is not identified. The laptop was plugged in on the Windows Best performance power mode. The guest does not expose cpufreq, and `/proc/cpuinfo` reports a constant 1996 MHz, which is not a measured frequency ([environment](data/rerun/environment-extra.txt)). The 2.0 GHz base clock gives a nominal compute ceiling and not a hard bound, because the host may run above base frequency. WSL2 hides host placement, frequency, and the governor.

## Practical recommendations

- Against a tuned BLAS at eight threads, consider CSR only below roughly 15% density.
- For a one-shot multiply with this project's kernels, converting a uniform input to CSR paid off at 40.04% density and no longer did at 50%.
- When the same A is reused, count the conversion once and compare total time over all multiplies. Near 90% density the gain is too small to rely on.
- Keep B row-major. At 9.96% density, tile width 512 was the fastest of the three tested.

## Reproducibility

The [README](README.md) records the commands to rebuild the kernels, rerun the 109 original configurations and 48 follow-up configurations, and regenerate the plots. `python3 crossover_ci.py` regenerates the paired intervals and Figure 2. `make bench-blas` builds the BLAS wrapper (needs `libopenblas-dev`), and `python3 analyze_rerun.py` regenerates Figure 7 and `data/rerun/summary.txt` from `data/blas/` and `data/rerun/`. The project includes the source and build scripts, original environment and validation logs, and both sets of raw timings, processed summaries, and figures. 

## AI use

Claude was used to plan the outline of the report, format the wording of the markdown files, brainstorm on ideas to start this project, organize up the scripts, and automatically generate the graphs from the data. Gemini was used for general questions on the topic and for debugging. I ran the project's experiments myself on my laptop, from my own terminal.

## Conclusion

The follow-up narrowed the kernel median crossover to **90.04%–100% actual density** in all four shape and pattern cases. The timing ranges overlap near the crossover, especially relative to the small clustered median gaps at 90.04%. For a one-shot multiply from dense A, the conversion cost favors dense in every follow-up case from about **60%** density upward. For repeated multiplies, the **50% uniform** examples recovered the estimated conversion cost on the second call. Row-major B with the widest tested tile was fastest in the layout sweep. Against a tuned OpenBLAS dense baseline, the eight-thread break-even falls to about 17%–19% density (14%–27% across BLAS repetitions), so the 90%–100% crossover describes the project's own dense loop only. The throughput and roofline findings apply to this WSL2 workload and to the stated model for memory traffic and peak throughput.
