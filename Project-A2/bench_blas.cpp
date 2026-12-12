// Reference BLAS sgemm timing for performance context only (not the project's own kernel).
// Usage: ./bench-blas M K N REPS   (set OPENBLAS_NUM_THREADS for the thread count)
// Output CSV: m,k,n,threads_env,rep,seconds,gflops,max_abs_err
#include <cblas.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <random>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 5) { std::cerr << "Usage: bench-blas M K N REPS\n"; return 2; }
    int m = std::atoi(argv[1]), k = std::atoi(argv[2]), n = std::atoi(argv[3]), reps = std::atoi(argv[4]);
    const char* t = std::getenv("OPENBLAS_NUM_THREADS");
    std::mt19937 gen(42); std::uniform_real_distribution<float> d(-1.f, 1.f);
    std::vector<float> a(size_t(m) * k), b(size_t(k) * n), c(size_t(m) * n);
    for (auto& x : a) x = d(gen);
    for (auto& x : b) x = d(gen);
    auto run = [&] {  // row-major C = A*B, beta = 0 (C is overwritten, like the project kernels)
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, m, n, k, 1.f, a.data(), k, b.data(), n, 0.f, c.data(), n);
    };
    run();  // warm-up, also used for the correctness check below
    double err = 0;  // 32 sampled outputs against a double-precision dot product
    for (int s = 0; s < 32; ++s) {
        size_t i = (size_t(s) * 977) % m, j = (size_t(s) * 613) % n; double ref = 0;
        for (int p = 0; p < k; ++p) ref += double(a[i * k + p]) * b[size_t(p) * n + j];
        err = std::max(err, std::abs(ref - c[i * n + j]));
    }
    if (err > 1e-2 * std::sqrt(double(k))) { std::cerr << "BLAS check failed, err=" << err << "\n"; return 1; }
    std::cout << "m,k,n,threads_env,rep,seconds,gflops,max_abs_err\n";
    for (int r = 0; r < reps; ++r) {
        auto t0 = std::chrono::steady_clock::now(); run();
        double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::cout << m << ',' << k << ',' << n << ',' << (t ? t : "default") << ',' << r << ',' << s << ','
                  << 2.0 * m * k * n / s / 1e9 << ',' << err << '\n';
    }
}
