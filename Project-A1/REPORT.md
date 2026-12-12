# Project A1 — CPU affinity and SMT interference

ECSE 4320 Advanced Computer Systems

## Research questions and hypotheses

| Mechanism | Question and hypothesis | Measurement and expected failure mode |
|---|---|---|
| CPU affinity | With the background worker fixed on CPU 3, does moving the foreground from its exposed sibling CPU 2 to CPU 4 reduce interference? I expected the move to reduce the slowdown because CPU 4 was exposed on a separate core. | Run the same fixed workload on CPUs 2 and 4, each with and without the background worker. Use each foreground CPU's own idle baseline. With no background worker, the move should offer little benefit if the two cores deliver similar performance. |
| SMT interference | Does a busy sibling slow the foreground on CPU 2? I expected an increase in runtime because sibling threads can compete for shared core execution resources. | Compare CPU 2 busy with CPU 2 idle, then compare against the corresponding busy-versus-idle result on CPU 4. The predicted effect can be weak when the workloads have little resource conflict or when the placement seen by the guest does not reflect simultaneous execution on host hardware. A specific risk for this design: the kernel is a single dependent chain, so it is latency-bound and uses only a small fraction of the core's issue slots. A sibling thread has plenty of idle slots to use, so even physical SMT siblings may show little slowdown. A weak result would therefore be weak evidence about SMT in general. |

The interaction hypothesis was that the **same-core slowdown would exceed the different-core slowdown**. Comparing both busy/idle ratios controls for differences in the two foreground CPUs' idle runtimes.

## Method

| Placement | Foreground logical CPU | Background worker |
|---|---:|---|
| Same core, idle | 2 | Off |
| Same core, busy | 2 | Pinned to CPU 3 |
| Different core, idle | 4 | Off |
| Different core, busy | 4 | Pinned to CPU 3 |

The topology check used Linux's affinity mask and thread sibling lists. In the topology exposed by WSL2, CPUs 2 and 3 share core 1 and CPU 4 is on core 2. All three are on socket 0 and NUMA node 0. The runner used taskset for both workers. In every busy trial, the background worker ran one chunk of the workload and signaled readiness before the foreground started. It continued running until the foreground finished.

The C kernel repeatedly applies three shift-and-XOR operations to a 64-bit state initialized to 1. Each iteration depends on the previous one. This creates a small, CPU-focused workload with the same fixed amount of work in every trial. The benchmark used CLOCK_MONOTONIC around the foreground loop and printed its checksum after timing. The runner separately collected user and system CPU time and voluntary and involuntary context switches through getrusage child-process statistics. Those OS statistics include foreground process startup and exit, while the wall clock in the C code covers the loop.

| Control | Recorded setting |
|---|---|
| Processor and OS | AMD Ryzen 7 5825U, Ubuntu 26.04.1 LTS under Microsoft WSL2, kernel 6.18.58.1-microsoft-standard-WSL2 |
| Exposed SMT topology | Eight cores with two logical CPUs per core. Guest SMT status was active. |
| Build and runner | GCC 15.2.0 with -O3, -std=c11, -Wall, and -Wextra. Python 3.14.4. |
| Foreground work | 414,350,588 iterations in every measured trial. The iteration count was calibrated before the trial rounds. |
| Repetitions and order | 10 rounds, with all four conditions shuffled within each round using seed 2026. |
| Frequency and background activity | The guest did not expose the CPU frequency governor or limits. Host frequency, scheduling, and unrelated host activity were uncontrolled. |
| Hardware counters | The runner attempted the optional counter pass, but the perf executable was unavailable. The timing run includes OS statistics. |

The [environment log](data/environment.txt) records the topology and tool output. The [raw trials](data/timing-trials.csv) record the condition, order, CPU, elapsed time, checksum, and OS statistics for each run.

### Correctness checks

The three-iteration benchmark matched the reference checksum **11177516664432764457**. Both full-length pilots produced **14602585177807916677**, and all 40 timed trials produced that same value. Each condition had ten trials with the intended CPU pinning and identical iteration counts. Matching checksums verify consistent computation across the conditions. The topology check verifies the CPU relationship exposed to Linux. See the [validation log](data/validation.txt).

## Results

| Condition | Median wall time (s) | Wall time range (s) | Median user CPU time (s) | Median voluntary context switches | Median involuntary context switches |
|---|---:|---:|---:|---:|---:|
| Same core, idle | 0.7465 | 0.7355–0.9990 | 0.7484 | 2.0 | 6.0 |
| Same core, busy | 0.7597 | 0.7482–1.0116 | 0.7590 | 2.0 | 4.0 |
| Different core, idle | 0.7505 | 0.7438–0.9984 | 0.7526 | 2.0 | 4.0 |
| Different core, busy | 0.7740 | 0.7614–1.0319 | 0.7758 | 1.5 | 3.5 |

![Run order, rounds 3-10 medians with bootstrap intervals, and slowdown and interaction estimates with 95% intervals](plots/smt-analysis.png)

*Figure 1. (a) Every trial in execution order; rounds 1-2 are shaded as warm-up, a label applied after seeing the data. (b) Rounds 3-10 with each condition's median and 95% bootstrap interval. (c) Median slowdowns and the interaction with 95% bootstrap intervals; hollow markers use all ten rounds (primary) and filled markers use rounds 3-10 (sensitivity).*

![Foreground wall time by CPU placement and background load for ten repetitions per condition](plots/smt-interaction.png)

*Figure 2. All ten rounds on one axis in milliseconds. Each dot is a trial, each vertical mark is a median, and the right column compares busy and idle medians for each placement. The axis extends to about 1,050 ms to include the warm-up trials, so Figure 1 is better for comparing conditions.*

For each placement, slowdown is 100 × (busy median ÷ idle median − 1). The same-core slowdown was **1.78%**, and the different-core slowdown was **3.13%**. Subtracting the different-core slowdown from the same-core slowdown gives an interaction of **−1.35 percentage points**, opposite the predicted direction. The wall-time ranges overlapped, and the different-core busy condition had the widest interquartile spread. A round-by-round check using the same busy/idle ratio comparison yielded a positive interaction in 2 of 10 rounds. No trials were dropped. [Processed results](data/summary.csv)

All four trials in round 1 took **0.998–1.032 s**, and the first two trials of round 2 also approached 1 s. Most subsequent trials clustered near 0.75 s. This run-order pattern suggests that the machine's performance changed during collection, although the available measurements cannot identify why. As a sensitivity check, using rounds 3–10 gives **1.71%** same-core slowdown and **2.67%** different-core slowdown, for an interaction of **-0.96 percentage points**. The ten-round estimates remain the primary results. [Run order and raw timings](data/timing-trials.csv)

The rounds 3–10 exclusion was chosen after seeing the data, so it is a sensitivity check and not a pre-registered rule. A likely contributor is that the workload was calibrated from pilots that ran in the slow phase (1.007 s on CPU 2 and 1.041 s on CPU 4, versus a typical trial of about 0.75 s). The calibration therefore targeted about 1 s of work that later ran in about 0.75 s. Warm-up rounds that are discarded before timing would remove this problem in a future run.

Uncertainty is quantified with a bootstrap that resamples trials within each condition ([script](bootstrap_ci.py), [output](data/bootstrap-ci.txt), seed 2026, 10,000 resamples). Over all ten rounds, the 95% intervals are wide: same-core slowdown −12.85% to +3.55%, different-core slowdown +1.27% to +18.90%, and interaction −21.58 to +0.96 percentage points. Over rounds 3–10, the intervals tighten to +0.67% to +2.84% (same core), +1.12% to +8.26% (different core), and −6.39 to +1.10 percentage points for the interaction. Both busy-versus-idle slowdowns are small but positive in the trimmed data. The interaction interval includes zero in both analyses, so the data cannot distinguish the same-core and different-core slowdowns. The different-core busy condition also had the widest interquartile range over all ten rounds (97.6 ms, versus 7.1 to 16.4 ms for the other three), and 22.2 ms over rounds 3–10, compared with 7.5 to 10.6 ms for the others.

## Interpretation

The observed run does not support the prediction of a larger same-core slowdown. The workload has a small working state and a chain of dependent integer operations, so shared core execution resources are the most relevant architectural hypothesis. The measurements cannot identify which hardware resources were contested. Linux affinity constrains guest CPU placement, while the experiment did not verify where or when the host ran those virtual CPUs. Host scheduling and frequency changes remain possible contributors to the runtime spread.

The benchmark limits what the result can show. Each iteration depends on the previous one, so the loop is bound by dependency latency and leaves most of the core's execution width unused. This is the situation in which a sibling thread should interfere least, so a small same-core slowdown would be plausible even on verified physical siblings. A foreground with several independent chains or a port-bound mix (multiplies, vector operations), or a sibling that thrashes the shared L1/L2 caches, would stress shared resources much harder. Those variants were not run, so this report makes no claim about SMT interference for such workloads.

The OS data give a limited check on the scheduling explanation. Median user CPU time tracked median wall time, and median involuntary context switches did not rise in either busy condition. The foreground OS statistics therefore provide no evidence that a higher guest context-switch rate caused the measured slowdowns. They cannot observe host-side scheduling or measure hardware contention directly.

The result is an estimate of the interaction in the measured WSL2 setup. A native Linux repeat with verified physical sibling placement, working `perf` counters, and a higher-ILP or cache-heavy workload would test whether the same pattern holds on the hardware.

The small gap between the two slowdown estimates, relative to the range across rounds, matters more than its sign. This run gives no reliable estimate of the penalty for physical SMT sharing. It does show how the workload behaved when pinned to the two placements exposed by WSL2.

### Comparison with published SMT behavior

Tullsen and Brown show that a thread stalled on a long-latency load can hold shared SMT resources that other threads need. That is one way co-scheduled threads interfere. Their workloads and hardware differ from mine, so the paper motivates the hypothesis and gives no numerical baseline for this dependent integer loop. Microsoft documents that WSL2 runs Linux in a managed VM and that Hyper-V schedules virtual processors on the host. The measured 1.78% and 3.13% slowdowns apply to the guest placements. Testing the physical-SMT hypothesis directly would require a native Linux run with verified CPU siblings. [Tullsen and Brown, long-latency loads in SMT](https://cseweb.ucsd.edu/~tullsen/smtload.pdf) · [Microsoft WSL architecture](https://learn.microsoft.com/en-us/windows/wsl/compare-versions) · [Microsoft Hyper-V scheduling](https://learn.microsoft.com/en-us/windows-server/virtualization/hyper-v/manage/manage-hyper-v-scheduler-types)

## Negative and failure cases

1. **The hypothesis was not supported.** I predicted a larger same-core slowdown. The point estimate went the other way (−1.35 percentage points), and the interaction interval includes zero. The data therefore neither confirm the prediction nor show a reversed effect.
2. **The affinity change gave no benefit.** With the background worker off, CPU 4's idle median was only **0.54%** higher than CPU 2's, about **4 ms**, compared with a much larger spread across repetitions. Moving the foreground between these CPUs did not help in this run.
3. **The measurement cannot answer the SMT question as built.** Under WSL2, the guest topology is reported by the virtual machine, and I did not verify that CPUs 2 and 3 run on sibling hardware threads on the host. The idle result in point 2 and the reversed interaction in point 1 are consistent with that. Together with the latency-bound kernel described above, this means the experiment could produce a null result even if physical SMT interference exists for other workloads.

## Pitfall: unpinned workers mistaken for SMT interference (AI-resilience checkpoint)

A plausible but flawed design would launch two CPU-bound workers and treat any change in runtime as SMT interference. The scheduler could place the workers on separate cores or migrate them during the trial. I corrected the design by checking sibling IDs, pinning both workers, keeping the background CPU fixed, and testing both placements with their own idle baselines. The readiness check also ensured that the foreground did not start before the background entered its workload. The correction controls placement in the guest. The WSL2 limitation still applies to host placement.

## Reproducibility

The [README](README.md) gives the CPU IDs, iteration count, seed, and exact rerun commands. The `data/` directory retains the raw and processed data, environment details, and validation output, and `plots/` holds the figure. `python3 bootstrap_ci.py` regenerates the confidence intervals in `data/bootstrap-ci.txt`. 

## AI use

Claude was used to plan the outline of the report, format the wording of the markdown files, brainstorm on ideas to start this project, organize up the scripts, and automatically generate the graphs from the data. Gemini was used for general questions on the topic and for debugging. I ran the project's experiments myself on my laptop, from my own terminal.

## Conclusion

Running a background worker increased the foreground median by **1.78%** on the exposed sibling placement and **3.13%** on the exposed separate-core placement. The **−1.35 percentage-point** interaction did not support the predicted extra same-core slowdown in this WSL2 run. The interaction's 95% bootstrap interval includes zero in both the ten-round and rounds 3–10 analyses, so the run cannot separate the two placements. The idle placements differed by only **0.54%**, so affinity alone offered little benefit for this workload. A repeat on native Linux would give more direct evidence about physical SMT.
