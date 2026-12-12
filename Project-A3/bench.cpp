#include "filters.hpp"
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <random>
#include <string>

using Clock = std::chrono::steady_clock;
using Time = Clock::time_point;
volatile std::size_t sink = 0;

static double elapsed(Time start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

static Key key_at(std::size_t i, Key seed) {
    return mix(static_cast<Key>(i) ^ mix(seed));
}

template<class Filter>
static void require_members(const Filter& filter, const std::vector<Key>& keys) {
    for (Key key : keys)
        if (!filter.contains(key))
            throw std::runtime_error("False negative on known member");
}

static void selftest() {
    for (unsigned width = 4; width <= 16; ++width) {
        Packed packed(129, width);
        Key mask = (Key{1} << width) - 1;
        for (std::size_t i = 0; i < 129; ++i)
            packed.set(i, mix(i) & mask);
        for (std::size_t i = 0; i < 129; ++i)
            if (packed.get(i) != (mix(i) & mask))
                throw std::runtime_error("Packed fingerprint round trip failed");
        packed.set(17, 0);
        for (std::size_t i = 0; i < 129; ++i)
            if (packed.get(i) != (i == 17 ? 0 : (mix(i) & mask)))
                throw std::runtime_error("Packed update changed a neighboring slot");
    }

    std::vector<Key> keys{0, 1, 2, 3, 4, 5, 6};
    BlockedBloom bloom(keys.size(), 12, 5);
    XorFilter xf(keys.size(), 12);
    for (auto key : keys)
        bloom.insert(key);
    xf.build(keys, 1);
    require_members(bloom, keys);
    require_members(xf, keys);

    CuckooFilter tiny(2, 8, 1);
    std::vector<Key> ledger;
    for (Key key = 0; key < tiny.capacity(); ++key) {
        if (!tiny.insert(key))
            throw std::runtime_error("Two-bucket fill failed");
        ledger.push_back(key);
    }
    if (tiny.insert(9999) || tiny.kicks < 128)
        throw std::runtime_error("Expected bounded insertion failure");
    require_members(tiny, ledger);
    for (Key key : ledger)
        if (!tiny.erase_known(key))
            throw std::runtime_error("Deletion of existing key failed");
    for (Key key : ledger)
        if (tiny.contains(key))
            throw std::runtime_error("Emptied filter still matches a key");
    CuckooFilter collision(2, 4, 123);
    if (!collision.insert(0))
        throw std::runtime_error("Initial collision-test insertion failed");
    Key colliding_key = 1;
    while (colliding_key < 10000 && !collision.contains(colliding_key))
        ++colliding_key;
    if (colliding_key == 10000 || !collision.insert(colliding_key) ||
        !collision.erase_known(0) || !collision.contains(colliding_key) ||
        !collision.erase_known(colliding_key) || collision.contains(0))
        throw std::runtime_error("Colliding fingerprint multiplicity was lost");
    std::cout << "Self-tests passed\n";
}

template<class Filter>
static void measure(const Filter& filter, const std::vector<Key>& keys, Key seed,
                    std::size_t negatives, std::size_t queries, double build_s,
                    int retries, std::size_t capacity) {
    std::size_t n = keys.size(), fp = 0;
    require_members(filter, keys);
    for (std::size_t i = 0; i < negatives; ++i)
        fp += filter.contains(key_at(n + i, seed));

    for (int share : {0, 50, 90}) {
        std::size_t negative_count = queries * share / 100;
        std::vector<Key> workload;
        workload.reserve(queries);
        std::mt19937_64 gen(mix(seed ^ 0x9da355ULL));
        std::uniform_int_distribution<std::size_t> member(0, n - 1);
        for (std::size_t i = 0; i < queries; ++i)
            workload.push_back(i < negative_count ? key_at(n + negatives + i, seed)
                                                  : keys[member(gen)]);
        std::shuffle(workload.begin(), workload.end(), gen);
        std::size_t hits = 0;
        for (std::size_t i = 0; i < std::min<std::size_t>(16384, queries); ++i)
            hits += filter.contains(workload[i]);
        sink = hits;

        hits = 0;
        auto start = Clock::now();
        for (Key key : workload)
            hits += filter.contains(key);
        double lookup_s = elapsed(start);
        sink = hits;
        if (hits < queries - negative_count || (share == 0 && hits != queries))
            throw std::runtime_error("Lookup hit count is below guaranteed positives");

        std::vector<double> latency;
        latency.reserve((queries + 31) / 32);
        for (std::size_t i = 0; i < queries; ++i) {
            if (i % 32 != 0) {
                hits += filter.contains(workload[i]);
                continue;
            }
            auto before = Clock::now();
            bool found = filter.contains(workload[i]);
            auto after = Clock::now();
            latency.push_back(std::chrono::duration<double, std::nano>(after - before).count());
            hits += found;
        }
        sink = hits;
        std::sort(latency.begin(), latency.end());
        auto percentile = [&](unsigned p) {
            return latency[(p * latency.size() + 99) / 100 - 1];
        };
        std::cout << share << ',' << fp << ',' << negatives << ',' << filter.bytes()
                  << ',' << capacity << ',' << build_s << ',' << retries << ',' << queries
                  << ',' << lookup_s << ',' << latency.size() << ',' << percentile(50)
                  << ',' << percentile(95) << ',' << percentile(99) << '\n';
    }
}

static void lookup(int argc, char** argv) {
    if (argc != 9)
        throw std::runtime_error("Usage: bench lookup filter n width hashes negatives queries seed");
    std::string name = argv[2];
    auto n = std::stoull(argv[3]);
    int width = std::stoi(argv[4]), hashes = std::stoi(argv[5]);
    auto negatives = std::stoull(argv[6]), queries = std::stoull(argv[7]);
    Key seed = std::stoull(argv[8]);
    if (!n || n > 50000000 || !negatives || !queries || width < 1 || width > 512 ||
        (name == "bloom" && (hashes < 1 || hashes > 512)) ||
        (name != "bloom" && (width < 4 || width > 16)))
        throw std::runtime_error("Invalid lookup benchmark arguments");
    std::vector<Key> keys(n);
    for (std::size_t i = 0; i < n; ++i)
        keys[i] = key_at(i, seed);

    if (name == "bloom") {
        auto start = Clock::now();
        BlockedBloom f(n, width, hashes);
        for (Key key : keys)
            f.insert(key);
        double build_s = elapsed(start);
        measure(f, keys, seed, negatives, queries, build_s, 0, 0);
    } else if (name == "xor") {
        auto start = Clock::now();
        XorFilter f(n, width);
        f.build(keys, seed);
        double build_s = elapsed(start);
        measure(f, keys, seed, negatives, queries, build_s, f.retries, 0);
    } else if (name == "cuckoo") {
        auto start = Clock::now();
        CuckooFilter f(buckets_for((n * 5 + 3) / 4), width, mix(seed));
        for (Key key : keys)
            if (!f.insert(key))
                throw std::runtime_error("Cuckoo lookup setup could not admit every key");
        double build_s = elapsed(start);
        measure(f, keys, seed, negatives, queries, build_s, 0, f.capacity());
    } else {
        throw std::runtime_error("Unknown filter");
    }
}

static void updates(int argc, char** argv) {
    if (argc != 7)
        throw std::runtime_error("Usage: bench updates minimum_slots width load batch seed");
    auto minimum = std::stoull(argv[2]), batch = std::stoull(argv[5]);
    int width = std::stoi(argv[3]);
    double target = std::stod(argv[4]);
    Key seed = std::stoull(argv[6]);
    if (minimum < 8 || minimum > 50000000 || !batch || width < 4 || width > 16 ||
        !(target > 0 && target < 1))
        throw std::runtime_error("Invalid update benchmark arguments");
    CuckooFilter filter(buckets_for(minimum), width, mix(seed));
    auto capacity = filter.capacity();
    auto wanted = static_cast<std::size_t>(capacity * target);
    std::vector<Key> ledger;
    ledger.reserve(wanted);
    std::size_t prefail = 0, next = 0;
    while (ledger.size() < wanted && prefail < 4096) {
        Key key = key_at(next++, seed);
        if (filter.insert(key))
            ledger.push_back(key);
        else
            ++prefail;
    }
    require_members(filter, ledger);
    double achieved = double(ledger.size()) / capacity;
    std::vector<Key> incoming(batch), admitted;
    admitted.reserve(batch);
    for (auto& key : incoming)
        key = key_at(next++, seed);

    auto prior_kicks = filter.kicks;
    auto start = Clock::now();
    for (Key key : incoming)
        if (filter.insert(key))
            admitted.push_back(key);
    double insert_s = elapsed(start);
    auto kicks = filter.kicks - prior_kicks;
    require_members(filter, ledger);
    require_members(filter, admitted);

    std::size_t deleted = 0;
    start = Clock::now();
    for (Key key : admitted)
        deleted += filter.erase_known(key);
    double delete_s = elapsed(start);
    if (deleted != admitted.size())
        throw std::runtime_error("Known-member deletion failed");
    require_members(filter, ledger);
    std::cout << capacity << ',' << achieved << ',' << prefail << ',' << batch << ','
              << admitted.size() << ',' << deleted << ',' << kicks << ','
              << insert_s << ',' << delete_s << '\n';
}

int main(int argc, char** argv) {
    try {
        std::cout << std::setprecision(12);
        std::string mode = argc > 1 ? argv[1] : "";
        if (mode == "selftest")
            selftest();
        else if (mode == "lookup")
            lookup(argc, argv);
        else if (mode == "updates")
            updates(argc, argv);
        else
            throw std::runtime_error("Choose selftest, lookup, or updates");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

