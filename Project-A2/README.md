# Project A2 — Dense vs. Sparse Matrix Multiplication

This project compares FP32 dense GEMM with compressed sparse row (CSR) SpMM on identical inputs. The working folder is Project-A2. See the [report](REPORT.md), [full-run trials](data/trials.csv), and [roofline plot](plots/roofline.png). The original sweep covered 109 benchmark configurations and 1,090 kernel timings. The crossover follow-up added 48 configurations and 480 kernel timings. [Follow-up trials](data/crossover/trials.csv)

## Where to run

Use **Bash inside Ubuntu WSL2** on the Dell Inspiron 14 5425. PowerShell can launch Ubuntu with the command wsl. Run the project commands below inside Ubuntu so the compiler, OpenMP runtime, and timing environment match the report. The host processor is an AMD Ryzen 7 5825U with eight physical cores and 16 logical threads. Use up to eight threads after checking how many physical cores are available in WSL2. Record the run as Ubuntu under WSL2. [Microsoft WSL documentation](https://learn.microsoft.com/en-us/windows/wsl/compare-versions) · [AMD processor specifications](https://www.amd.com/en/support/downloads/drivers.html/processors/ryzen/ryzen-5000-series/amd-ryzen-7-5825u.html)

## Verify the build and smoke test

Run the commands from the Project-A2 directory. The package installation is needed only if the dependencies are missing.

~~~bash
sudo apt update
sudo apt install build-essential python3 python3-matplotlib python3-pil python3-numpy python3-pandas util-linux libopenblas-dev
make
lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE
taskset -pc $$
nl -ba bench.cpp | sed -n '38,49p'
grep 'loop vectorized' vectorization.txt

python3 sweep.py --quick --threads 1 2 --reps 3
python3 plot.py --data data/quick --plots plots/quick
~~~

The smoke test validates both kernels and exercises the runner and plotter. Its performance CSV covers one small rectangular shape and only the two-thread SIMD configuration. Three repetitions of each kernel at each of four densities yield 24 timing rows. The report uses the full sweep for its performance conclusions.

## Run the full measurement suite

If your full sweep already ran in another copy of the project, transfer its trials.csv, bandwidth.csv, and environment log into this project's data directory. The full data files are directly under data. The smoke data is under data/quick.

Run the following in Bash inside Project-A2. On the Ryzen laptop, leave the thread list at 1, 2, 4, and 8 if WSL2 exposes eight allowed cores. Otherwise adjust it and use the same maximum thread count for the peak estimate. Keep the laptop plugged in, close other heavy applications, and record the power mode you used.

~~~bash
export OMP_PLACES=cores OMP_PROC_BIND=close OMP_DYNAMIC=FALSE
mkdir -p data
{
    uname -a
    cat /etc/os-release
    lscpu
    lscpu -e=CPU,CORE,SOCKET,NODE,ONLINE
    taskset -pc $$
    g++ --version
    python3 --version
    make -B -n
    grep -H . /sys/devices/system/cpu/cpufreq/policy*/scaling_governor \
        2>/dev/null || echo 'CPU governor not exposed in the guest'
    printf 'OMP_PLACES=%s OMP_PROC_BIND=%s OMP_DYNAMIC=%s\n' \
        "$OMP_PLACES" "$OMP_PROC_BIND" "$OMP_DYNAMIC"
} > data/environment.txt

set -o pipefail
python3 sweep.py --threads 1 2 4 8 --reps 5 \
    --cache-k 16 32 128 512 2048 8192 32768 \
    --triad-elements 16777216 2>&1 | tee data/full-run.log
python3 plot.py --peak-gflops 512 --cache-mib 16
~~~

The 512 GFLOP/s input is a **nominal eight-core FP32 ceiling** at the 2.0 GHz base clock, using eight lanes per 256-bit vector, up to two vector FMAs per cycle per core, and two operations per lane per FMA. Use 256 GFLOP/s for four cores under the same assumptions, or multiply the largest actual thread count by 64 GFLOP/s. The estimate does not measure sustained all-core frequency. The plotted memory ceiling uses the full sweep's measured triad bandwidth at that thread count. Three arrays of 16,777,216 FP32 elements occupy 192 MiB together, larger than the 16 MiB L3. [AMD processor specifications](https://www.amd.com/en/support/downloads/drivers.html/processors/ryzen/ryzen-5000-series/amd-ryzen-7-5825u.html) · [Zen 3 FMA throughput measurements, Figure 4.4](https://gac.udc.es/tesis/MarcosHorroVarela.pdf#page=157)

## Refine the density crossover

The follow-up remeasures the original 50% and 100% endpoints and samples 60%, 70%, 80%, and 90%. The completed follow-up brackets the median reversal between 90.04% and 100% actual density for all four shape and pattern combinations. Run the commands from Project-A2 after building the benchmark and setting the OpenMP configuration above. [Follow-up summary](data/crossover/summary.csv) · [Follow-up plots](plots/crossover/)

~~~bash
python3 sweep.py --crossover --threads 1 2 4 8 --reps 5
python3 plot.py --data data/crossover --plots plots/crossover
python3 crossover_ci.py data/crossover/trials.csv --plots plots/crossover
~~~

The commands write follow-up results under `data/crossover/` and `plots/crossover/`. Use the timing ranges from the same run when interpreting the median reversal. The [combined comparison](plots/crossover/density-crossover.png) uses the same axes for both shapes and both patterns. The paired CSR/dense ratio analysis ([ratio-ci.png](plots/crossover/ratio-ci.png), [paired-ci.txt](data/crossover/paired-ci.txt)) gives 95% bootstrap intervals for the median ratio at each density.

## Reference BLAS context and reruns

These steps need `libopenblas-dev`. The BLAS wrapper is only for performance context. The project kernels are the benchmark. Run them from Project-A2 after `make`.

~~~bash
make bench-blas
mkdir -p data/blas data/rerun
for t in 1 2 4 8; do
  for shape in "512 512 512" "256 1024 384" "128 32768 512"; do
    OPENBLAS_NUM_THREADS=$t ./bench-blas $shape 15 | tail -n +2 >> data/blas/trials-body.csv
  done
done
echo "m,k,n,threads_env,rep,seconds,gflops,max_abs_err" | cat - data/blas/trials-body.csv > data/blas/trials.csv && rm data/blas/trials-body.csv

export OMP_PLACES=cores OMP_PROC_BIND=close OMP_DYNAMIC=FALSE
for t in 1 2 4 8; do ./bench-simd triad 16777216 $t 30 | tail -n +2 >> data/rerun/triad-body.csv; done
echo "rep,count,threads,seconds,gb_s" | cat - data/rerun/triad-body.csv > data/rerun/bandwidth30.csv && rm data/rerun/triad-body.csv
rm -f data/rerun/same-case.txt
for i in $(seq 1 10); do ./bench-simd 512 512 512 0.1 uniform row 128 8 5 42 0 >> data/rerun/same-case.txt; done
python3 analyze_rerun.py
~~~

`same-case.txt` has no header. Its columns are repetition, kernel, nonzeros, kernel seconds, conversion seconds, FLOPs, and footprint bytes, and each invocation contributes ten lines. [environment-extra.txt](data/rerun/environment-extra.txt) records the power mode and the missing cpufreq information.

## Where to find the full-run outputs

| Output | Contents |
|---|---|
| data/trials.csv and data/full-run.log | Raw timings, seeds, workload configuration, and correctness completion message |
| data/bandwidth.csv and data/environment.txt | Streaming bandwidth and run environment |
| data/summary.csv and data/amortization.csv | Timing, modeled intensity, and conversion-amortization summaries |
| plots/density-*.png | Kernel medians, trial ranges, and sampled crossover brackets for each shape and pattern |
| plots/scaling.png | Separate scalar, SIMD, multithreaded, and combined comparisons |
| plots/working-set.png | Throughput versus modeled matrix footprint |
| plots/layout.png | Row-major versus column-major storage of B at three output tile widths. Panels share a runtime scale. |
| data/blas/trials.csv, data/rerun/, and plots/blas-context.png | OpenBLAS reference timings, triad rerun, repeat-invocation spread, and the BLAS comparison figure (see analyze_rerun.py) |
| plots/roofline.png | Achieved throughput versus arithmetic intensity, with modeled DRAM and compute limits |
| plots/crossover/ratio-ci.png and data/crossover/paired-ci.txt | Paired CSR/dense runtime ratio with 95% bootstrap intervals from 50% to 100% density |

The [plotting script](plot.py) calls [figure_details.py](figure_details.py) to render the figures. [crossover_ci.py](crossover_ci.py) computes the paired intervals and draws the ratio figure.


