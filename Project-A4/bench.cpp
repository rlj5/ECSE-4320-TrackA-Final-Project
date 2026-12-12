#include "hash_table.hpp"
#include <algorithm>
#include <atomic>
#include <barrier>
#include <chrono>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <memory>
#include <pthread.h>
#include <random>
#include <sched.h>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>

using Clock = std::chrono::steady_clock;
enum class Kind { find, insert, erase };
struct Op { Kind kind; Key key; };

static std::size_t bucket_count(std::size_t n) {
    std::size_t buckets = stripes;
    while (buckets < 2 * n)
        buckets *= 2;
    return buckets;
}

static std::vector<int> allowed_cpus() {
    cpu_set_t set;
    CPU_ZERO(&set);
    if (sched_getaffinity(0, sizeof(set), &set) != 0)
        throw std::runtime_error("Could not read CPU affinity");
    std::vector<int> cpus;
    for (int i = 0; i < CPU_SETSIZE; ++i)
        if (CPU_ISSET(i, &set))
            cpus.push_back(i);
    return cpus;
}

template<class Fn>
static double parallel(std::size_t workers, Fn&& fn) {
    auto cpus = allowed_cpus();
    if (!workers || workers > std::min<std::size_t>(256, cpus.size()))
        throw std::runtime_error("Invalid worker count for allowed CPU list");
    Clock::time_point start, end;
    std::atomic<bool> pin_failed{false};
    std::barrier ready(static_cast<std::ptrdiff_t>(workers + 1),
                       [&]() noexcept { start = Clock::now(); });
    std::barrier done(static_cast<std::ptrdiff_t>(workers + 1),
                      [&]() noexcept { end = Clock::now(); });
    std::vector<std::thread> threads;
    threads.reserve(workers);
    for (std::size_t i = 0; i < workers; ++i) {
        threads.emplace_back([&, i] {
            cpu_set_t set;
            CPU_ZERO(&set);
            CPU_SET(cpus[i], &set);
            if (pthread_setaffinity_np(pthread_self(), sizeof(set), &set) != 0)
                pin_failed.store(true, std::memory_order_relaxed);
            ready.arrive_and_wait();
            if (!pin_failed.load(std::memory_order_relaxed))
                fn(i);
            done.arrive_and_wait();
        });
    }
    ready.arrive_and_wait();
    done.arrive_and_wait();
    for (auto& thread : threads)
        thread.join();
    if (pin_failed)
        throw std::runtime_error("Could not pin worker threads");
    return std::chrono::duration<double>(end - start).count();
}

static Value value_for(Key key) { return mix(key) | 1; }

template<class Table>
static Value apply(Table& table, Op op) {
    switch (op.kind) {
        case Kind::find: return table.find(op.key).value_or(0);
        case Kind::insert: return table.insert(op.key, value_for(op.key));
        case Kind::erase: return table.erase(op.key);
    }
    throw std::logic_error("Unknown operation");
}

static Op random_op(std::mt19937_64& rng, Key key) {
    switch (rng() % 3) {
        case 0: return {Kind::insert, key};
        case 1: return {Kind::erase, key};
        default: return {Kind::find, key};
    }
}

using Trace = std::vector<std::vector<Op>>;

template<class Table>
static void stress(std::size_t workers, std::size_t operations, Key seed) {
    constexpr std::size_t domain = 128;
    Table exclusive(bucket_count(domain * workers));
    Trace trace(workers);
    std::vector<std::vector<Value>> expected(workers);
    std::vector<std::unordered_map<Key, Value>> reference(workers);
    for (std::size_t w = 0; w < workers; ++w) {
        std::mt19937_64 rng(mix(seed + w));
        auto& model = reference[w];
        for (std::size_t i = 0; i < operations; ++i) {
            Key key = w * domain + rng() % domain;
            Op op = random_op(rng, key);
            trace[w].push_back(op);
            if (op.kind == Kind::insert)
                expected[w].push_back(model.emplace(key, value_for(key)).second);
            else if (op.kind == Kind::erase)
                expected[w].push_back(model.erase(key));
            else {
                auto it = model.find(key);
                expected[w].push_back(it == model.end() ? 0 : it->second);
            }
        }
    }
    std::atomic<bool> mismatch{false};
    parallel(workers, [&](std::size_t w) {
        for (std::size_t i = 0; i < operations; ++i)
            if (apply(exclusive, trace[w][i]) != expected[w][i])
                mismatch.store(true, std::memory_order_relaxed);
    });
    if (mismatch)
        throw std::runtime_error("Operation result differs from sequential reference");
    for (std::size_t w = 0; w < workers; ++w) {
        for (Key key = w * domain; key < (w + 1) * domain; ++key) {
            auto it = reference[w].find(key);
            Value want = it == reference[w].end() ? 0 : it->second;
            if (exclusive.find(key).value_or(0) != want)
                throw std::runtime_error("Final state differs from sequential reference");
        }
    }

    Table shared(bucket_count(domain));
    std::vector<std::vector<long long>> deltas(workers, std::vector<long long>(domain));
    for (std::size_t w = 0; w < workers; ++w) {
        std::mt19937_64 rng(mix(seed + w + 912));
        for (auto& op : trace[w]) {
            Key key = rng() % domain;
            op = random_op(rng, key);
        }
    }
    parallel(workers, [&](std::size_t w) {
        for (auto op : trace[w]) {
            Value result = apply(shared, op);
            if (op.kind == Kind::insert)
                deltas[w][op.key] += static_cast<long long>(result);
            else if (op.kind == Kind::erase)
                deltas[w][op.key] -= static_cast<long long>(result);
            else if (result != 0 && result != value_for(op.key))
                mismatch.store(true, std::memory_order_relaxed);
        }
    });
    if (mismatch)
        throw std::runtime_error("Shared lookup returned a corrupt value");
    for (Key key = 0; key < domain; ++key) {
        long long count = 0;
        for (const auto& worker : deltas)
            count += worker[key];
        if ((count != 0 && count != 1) ||
            shared.find(key).value_or(0) != (count == 1 ? value_for(key) : 0))
            throw std::runtime_error("Shared final state violates successful-operation accounting");
    }
}

static Trace make_trace(const std::string& workload, const std::string& pattern,
                        std::size_t n, std::size_t workers, std::size_t operations, Key seed) {
    std::vector<Key> hot;
    if (pattern == "hot") {
        for (Key key = 0; key < 2 * n; ++key)
            if (mix(key) % stripes == 0)
                hot.push_back(key);
    }
    Trace trace(workers);
    for (std::size_t w = 0; w < workers; ++w) {
        std::mt19937_64 rng(mix(seed + w));
        for (std::size_t i = w; i < operations; i += workers) {
            if (workload == "insert") {
                trace[w].push_back({Kind::insert, n + i});
            } else if (workload == "erase" && i % 5 != 0) {
                trace[w].push_back({Kind::erase, i});
            } else if (workload == "mixed") {
                auto key = !hot.empty() && rng() % 10 != 0
                    ? hot[rng() % hot.size()] : rng() % (2 * n);
                auto kind = i % 100 < 70 ? Kind::find : (i % 100 < 85 ? Kind::insert : Kind::erase);
                trace[w].push_back({kind, key});
            } else {
                trace[w].push_back({Kind::find, rng() % n});
            }
        }
        std::shuffle(trace[w].begin(), trace[w].end(), rng);
    }
    return trace;
}

template<class Table>
static void bench(const std::string& workload, const std::string& pattern, std::size_t n,
                  std::size_t workers, std::size_t operations, Key seed) {
    if (workload == "insert" || workload == "erase")
        operations = n;
    auto trace = make_trace(workload, pattern, n, workers, operations, seed);
    auto fresh = [&] {
        auto table = std::make_unique<Table>(bucket_count(n));
        for (Key key = 0; key < n; ++key)
            table->insert(key, value_for(key));
        return table;
    };
    auto table = fresh();
    std::vector<std::size_t> successes(workers);
    auto runtime = parallel(workers, [&](std::size_t w) {
        std::size_t found = 0;
        for (auto op : trace[w])
            found += apply(*table, op) != 0;
        successes[w] = found;
    });
    std::size_t success = 0;
    for (auto x : successes)
        success += x;
    if ((workload == "insert" || workload == "lookup") && success != operations)
        throw std::runtime_error("Expected all benchmark operations to succeed");

    double p95 = 0, p99 = 0;
    std::size_t samples = 0;
    if (!std::getenv("A4_THROUGHPUT_ONLY")) {
        table.reset();
        table = fresh();
        std::vector<std::vector<double>> timings(workers);
        for (std::size_t w = 0; w < workers; ++w)
            timings[w].reserve((trace[w].size() + 63) / 64);
        parallel(workers, [&](std::size_t w) {
            for (std::size_t i = 0; i < trace[w].size(); ++i) {
                if (i % 64 != 0) {
                    apply(*table, trace[w][i]);
                    continue;
                }
                auto start = Clock::now();
                auto result = apply(*table, trace[w][i]);
                auto stop = Clock::now();
                successes[w] += result != 0;
                timings[w].push_back(std::chrono::duration<double, std::nano>(stop - start).count());
            }
        });
        std::vector<double> merged;
        for (const auto& part : timings)
            merged.insert(merged.end(), part.begin(), part.end());
        std::sort(merged.begin(), merged.end());
        samples = merged.size();
        p95 = merged[(95 * samples + 99) / 100 - 1];
        p99 = merged[(99 * samples + 99) / 100 - 1];
    }
    std::cout << operations << ',' << runtime << ',' << success << ','
              << samples << ',' << p95 << ',' << p99 << '\n';
}

#ifndef A4_LINE_SIZE
#define A4_LINE_SIZE 64
#endif
static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
struct alignas(A4_LINE_SIZE) Padded {
    std::atomic<std::uint64_t> value{0};
};

static void sharing(const std::string& layout, std::size_t workers, std::size_t iterations) {
    constexpr std::size_t max_workers = 256;
    if (!iterations || workers > max_workers)
        throw std::runtime_error("Invalid false-sharing dimensions");
    alignas(A4_LINE_SIZE) std::array<std::atomic<std::uint64_t>, max_workers> compact{};
    std::array<Padded, max_workers> padded{};
    auto slot = [&](std::size_t i) -> std::atomic<std::uint64_t>& {
        return layout == "padded" ? padded[i].value : compact[i];
    };
    auto runtime = parallel(workers, [&](std::size_t w) {
        auto& x = slot(w);
        for (std::size_t i = 0; i < iterations; ++i)
            x.fetch_add(1, std::memory_order_relaxed);
    });
    for (std::size_t w = 0; w < workers; ++w)
        if (slot(w).load(std::memory_order_relaxed) != iterations)
            throw std::runtime_error("Incorrect final counter");
    std::cout << workers * iterations << ',' << runtime << ',' << A4_LINE_SIZE << '\n';
}

template<class Table>
static void dispatch(int argc, char** argv) {
    std::string action = argv[1];
    if (action == "stress" && argc == 6) {
        auto workers = std::stoull(argv[3]), ops = std::stoull(argv[4]);
        if (!ops)
            throw std::runtime_error("Stress operation count must be positive");
        stress<Table>(workers, ops, std::stoull(argv[5]));
        std::cout << "Stress passed\n";
    } else if (action == "bench" && argc == 9) {
        std::string workload = argv[3], pattern = argv[4];
        auto n = std::stoull(argv[5]), workers = std::stoull(argv[6]);
        auto ops = std::stoull(argv[7]), seed = std::stoull(argv[8]);
        if (!n || !workers || !ops ||
            (workload != "lookup" && workload != "insert" && workload != "erase" && workload != "mixed") ||
            (pattern != "uniform" && !(pattern == "hot" && workload == "mixed")))
            throw std::runtime_error("Invalid benchmark arguments");
        bench<Table>(workload, pattern, n, workers, ops, seed);
    } else {
        throw std::runtime_error("Use stress LOCK THREADS OPS_PER_WORKER SEED or bench LOCK WORKLOAD PATTERN KEYS THREADS OPS SEED");
    }
}

int main(int argc, char** argv) {
    try {
        std::cout << std::setprecision(12);
        if (argc == 5 && std::string(argv[1]) == "sharing") {
            std::string layout = argv[2];
            if (layout != "compact" && layout != "padded")
                throw std::runtime_error("Use sharing compact|padded THREADS ITERATIONS_PER_WORKER");
            sharing(layout, std::stoull(argv[3]), std::stoull(argv[4]));
        } else if (argc > 2 && std::string(argv[2]) == "global") {
            dispatch<HashTable<1>>(argc, argv);
        } else if (argc > 2 && std::string(argv[2]) == "striped") {
            dispatch<HashTable<stripes>>(argc, argv);
        } else {
            throw std::runtime_error("Choose bench, stress, or sharing");
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

