#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>
#include <omp.h>

using Clock = std::chrono::steady_clock;
using Values = std::vector<float>;

struct CSR {
    std::vector<int> row, col;
    Values value;
};

static CSR compress(const Values& a, int m, int k) {
    CSR s;
    s.row.push_back(0);
    for (int i = 0; i < m; ++i) {
        for (int p = 0; p < k; ++p) {
            float v = a[std::size_t(i) * k + p];
            if (v != 0) {
                s.col.push_back(p);
                s.value.push_back(v);
            }
        }
        s.row.push_back(static_cast<int>(s.col.size()));
    }
    return s;
}

template<bool Column>
static inline void update(float* c, const float* b, float a, int p,
                          int j0, int j1, int k, int n) {
#if USE_SIMD
    #pragma omp simd
#endif
    for (int j = j0; j < j1; ++j) {
        std::size_t index = Column ? std::size_t(j) * k + p
                                   : std::size_t(p) * n + j;
        c[j] += a * b[index];
    }
}

template<bool Sparse, bool Column>
static void multiply(const Values& a, const CSR& s, const Values& b, Values& c,
                     int m, int k, int n, int threads, int tile) {
    #pragma omp parallel for schedule(static) num_threads(threads) if(threads > 1)
    for (int i = 0; i < m; ++i) {
        float* out = c.data() + std::size_t(i) * n;
        std::fill_n(out, n, 0.0f);
        int first = Sparse ? s.row[i] : 0;
        int last = Sparse ? s.row[i + 1] : k;
        for (int j0 = 0; j0 < n; j0 += tile) {
            int j1 = std::min(j0 + tile, n);
            for (int idx = first; idx < last; ++idx) {
                int p = Sparse ? s.col[idx] : idx;
                float v = Sparse ? s.value[idx] : a[std::size_t(i) * k + p];
                update<Column>(out, b.data(), v, p, j0, j1, k, n);
            }
        }
    }
}

static double seconds(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

static void triad(float* __restrict__ out, const float* __restrict__ b,
                  const float* __restrict__ c, int count, int threads, float scale) {
    #pragma omp parallel for simd schedule(static) num_threads(threads)
    for (int i = 0; i < count; ++i)
        out[i] = b[i] + scale * c[i];
}

int main(int argc, char** argv) {
    try {
        omp_set_dynamic(0);
        std::cout << std::setprecision(12);
        if (argc == 5 && std::string(argv[1]) == "triad") {
            int count = std::stoi(argv[2]), threads = std::stoi(argv[3]);
            int reps = std::stoi(argv[4]);
            if (count < 1 || threads < 1 || reps < 1)
                throw std::runtime_error("Triad arguments must be positive");
            Values out(count), b(count, 2), c(count, 3);
            triad(out.data(), b.data(), c.data(), count, threads, 1.0f);
            std::cout << "rep,count,threads,seconds,gb_s\n";
            for (int r = 0; r < reps; ++r) {
                float scale = 2.0f + r;
                auto start = Clock::now();
                triad(out.data(), b.data(), c.data(), count, threads, scale);
                double elapsed = seconds(start);
                if (out[r % count] != 2.0f + 3.0f * scale)
                    throw std::runtime_error("Triad validation failed");
                std::cout << r << ',' << count << ',' << threads << ',' << elapsed
                          << ',' << (12.0 * count / elapsed / 1e9) << '\n';
            }
            return 0;
        }
        if (argc != 12)
            throw std::runtime_error(
                "Usage: bench M K N density pattern layout tile threads reps seed full_check");
        int m = std::stoi(argv[1]), k = std::stoi(argv[2]), n = std::stoi(argv[3]);
        double density = std::stod(argv[4]);
        std::string pattern = argv[5], layout = argv[6];
        int tile = std::stoi(argv[7]), threads = std::stoi(argv[8]);
        int reps = std::stoi(argv[9]), seed = std::stoi(argv[10]);
        bool full = std::stoi(argv[11]) != 0;
        if (m < 1 || k < 1 || n < 1 || tile < 1 || threads < 1 || reps < 1 ||
            !std::isfinite(density) || density < 0 || density > 1 ||
            (pattern != "uniform" && pattern != "clustered") ||
            (layout != "row" && layout != "column"))
            throw std::runtime_error("Invalid matrix benchmark arguments");

        Values a(std::size_t(m) * k), b(std::size_t(k) * n);
        Values stored_b(b.size()), out(std::size_t(m) * n);
        int per_row = static_cast<int>(std::lround(density * k));
        std::vector<int> columns(k);
        std::iota(columns.begin(), columns.end(), 0);
        std::mt19937 rng(seed);
        const float nonzero[] = {-3, -2, -1, 1, 2, 3};
        int block_start = 0;
        for (int i = 0; i < m; ++i) {
            if (pattern == "uniform")
                std::shuffle(columns.begin(), columns.end(), rng);
            else if (i % 16 == 0)
                block_start = std::uniform_int_distribution<int>(0, k - per_row)(rng);
            for (int j = 0; j < per_row; ++j) {
                int p = pattern == "uniform" ? columns[j] : block_start + j;
                a[std::size_t(i) * k + p] = nonzero[rng() % 6];
            }
        }
        bool column = layout == "column";
        for (int p = 0; p < k; ++p) {
            for (int j = 0; j < n; ++j) {
                auto index = std::size_t(p) * n + j;
                b[index] = static_cast<int>(rng() % 7) - 3;
                stored_b[column ? std::size_t(j) * k + p : index] = b[index];
            }
        }

        auto validate = [&] {
            std::size_t sample_count = full ? out.size() : std::min<std::size_t>(32, out.size());
            for (std::size_t s = 0; s < sample_count; ++s) {
                std::size_t idx = sample_count == 1 ? 0 : s * (out.size() - 1) / (sample_count - 1);
                std::size_t i = idx / n, j = idx % n;
                double expected = 0;
                for (int p = 0; p < k; ++p)
                    expected += double(a[i * k + p]) * b[std::size_t(p) * n + j];
                if (std::abs(out[idx] - expected) > 1e-5 * std::max(1.0, std::abs(expected)))
                    throw std::runtime_error("Matrix validation failed");
            }
        };

        auto run = [&](bool sparse, const CSR& s) {
            if (sparse && column) multiply<true, true>(a, s, stored_b, out, m, k, n, threads, tile);
            else if (sparse) multiply<true, false>(a, s, stored_b, out, m, k, n, threads, tile);
            else if (column) multiply<false, true>(a, s, stored_b, out, m, k, n, threads, tile);
            else multiply<false, false>(a, s, stored_b, out, m, k, n, threads, tile);
        };
        CSR s = compress(a, m, k);
        if (s.value.size() != std::size_t(m) * per_row)
            throw std::runtime_error("Incorrect CSR nonzero count");
        run(false, s);
        validate();
        run(true, s);
        validate();

        std::vector<double> kernel_times(std::size_t(reps) * 2);
        for (int r = 0; r < reps; ++r) {
            for (int pass = 0; pass < 2; ++pass) {
                bool sparse = (pass + r + seed) % 2 != 0;
                auto start = Clock::now();
                run(sparse, s);
                kernel_times[std::size_t(r) * 2 + sparse] = seconds(start);
                validate();
            }
        }

        for (int r = 0; r < reps; ++r) {
            auto start = Clock::now();
            CSR fresh = compress(a, m, k);
            double conversion = seconds(start);
            if (fresh.row != s.row || fresh.col != s.col || fresh.value != s.value)
                throw std::runtime_error("CSR conversion mismatch");
            for (int pass = 0; pass < 2; ++pass) {
                bool sparse = (pass + r + seed) % 2 != 0;
                double elapsed = kernel_times[std::size_t(r) * 2 + sparse];
                auto nnz = s.value.size();
                double flops = 2.0 * n * (sparse ? nnz : double(m) * k);
                double bytes = 4.0 * (double(k) * n + double(m) * n);
                bytes += sparse ? 8.0 * nnz + 4.0 * (m + 1) : 4.0 * m * k;
                std::cout << r << ',' << (sparse ? "csr" : "dense") << ','
                          << nnz << ',' << elapsed << ',' << conversion << ','
                          << flops << ',' << bytes << '\n';
            }
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

