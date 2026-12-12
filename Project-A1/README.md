# Project A1 — CPU affinity and SMT interference

This ECSE 4320 project measures how a competing worker changes the runtime of a fixed integer workload. CPU affinity controls where the foreground and background workers run. The experiment compares CPUs exposed as SMT siblings with CPUs exposed on separate cores.

Read the [report](REPORT.md) for the hypotheses, method, results, and limitations. The [full run](data/) contains 40 measured trials. In that WSL2 run, the median slowdown was 1.78% for the same-core placement and 3.13% for the different-core placement. The 95% bootstrap interval for the interaction includes zero, so the run cannot separate the two placements.

## Run the experiment

Open Bash in this directory on Linux. The setup script targets Ubuntu and Debian. Run it once if the dependencies are missing.

~~~bash
bash setup.sh
bash run.sh --check
bash run.sh --reps 1 --steps 1000000
bash run.sh --a 2 --b 3 --c 4 --steps 414350588 --reps 10 --seed 2026
~~~

The first run after the topology check is a four-trial smoke test. The last command uses the settings of the submitted full run. Omit the fixed step argument to calibrate the workload on another machine. The runner creates matching numbered directories, such as data/run-001 and plots/run-001, for each new run. The submitted full-run results were placed directly in data/ and plots/. It checks the reference and pilot checksums, and verifies the checksum on every timed trial.

The defaults use CPUs 2 and 3 as exposed SMT siblings and CPU 4 as the separate-core comparison. If your machine has different CPU numbering, use the commands below to choose allowed CPUs, then supply the matching IDs with the three CPU arguments. For a physical SMT comparison, run on native Linux.

~~~bash
lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE
taskset -pc $$
bash run.sh --help
~~~

Append `--perf` to the full-run command to attempt the optional Linux perf pass. The primary timing run includes OS CPU-time and context-switch statistics even if the counter pass is skipped.

## Reproduce the submitted plot

~~~bash
python3 analyze.py data/timing-trials.csv --plot-dir plots
python3 bootstrap_ci.py data/timing-trials.csv
python3 plot_results.py data/timing-trials.csv --plot-dir plots
~~~

## Files

| Path | Contents |
|---|---|
| [REPORT.md](REPORT.md) | Experimental report, negative case, and AI-use disclosure |
| [bench.c](bench.c) | C workload and checksum |
| [setup.sh](setup.sh), [run.sh](run.sh), [run.py](run.py) | Dependency setup, experiment runner, checks, and data capture |
| [analyze.py](analyze.py) | Trial validation, median slowdown calculations, and the single-axis plot |
| [bootstrap_ci.py](bootstrap_ci.py), [plot_results.py](plot_results.py) | Bootstrap intervals and the three-panel figure |
| [timing-trials.csv](data/timing-trials.csv) | Raw runtime, checksum, and OS statistics for all 40 trials |
| [summary.csv](data/summary.csv), [effects.txt](data/effects.txt), [bootstrap-ci.txt](data/bootstrap-ci.txt), [smt-analysis.png](plots/smt-analysis.png), [smt-interaction.png](plots/smt-interaction.png) | Processed results, intervals, and figures |
| [environment.txt](data/environment.txt), [validation.txt](data/validation.txt) | Hardware, software, and correctness checks |

The [smoke-test data](data/smoke/) and [plot](plots/smoke/smt-interaction.png) document the four-trial setup check. The top-level data/ and plots/ files supply all results in the report.

