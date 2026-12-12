#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <optional>
#include <vector>

using Key = std::uint64_t;
using Value = std::uint64_t;
constexpr std::size_t stripes = 64;

inline Key mix(Key x) {
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

template<std::size_t LockCount>
class HashTable {
    struct Entry {
        Key key;
        Value value;
    };

    std::vector<std::vector<Entry>> buckets;
    std::array<std::mutex, LockCount> locks;

    std::size_t bucket_of(Key key) const {
        return mix(key) % buckets.size();
    }

public:
    explicit HashTable(std::size_t buckets_count) : buckets(buckets_count) {}

    bool insert(Key key, Value value) {
        auto index = bucket_of(key);
        std::lock_guard guard(locks[index % LockCount]);
        auto& bucket = buckets[index];
        for (const auto& item : bucket)
            if (item.key == key)
                return false;
        bucket.push_back({key, value});
        return true;
    }

    std::optional<Value> find(Key key) {
        auto index = bucket_of(key);
        std::lock_guard guard(locks[index % LockCount]);
        for (const auto& item : buckets[index])
            if (item.key == key)
                return item.value;
        return std::nullopt;
    }

    bool erase(Key key) {
        auto index = bucket_of(key);
        std::lock_guard guard(locks[index % LockCount]);
        auto& bucket = buckets[index];
        for (std::size_t i = 0; i < bucket.size(); ++i) {
            if (bucket[i].key == key) {
                bucket[i] = bucket.back();
                bucket.pop_back();
                return true;
            }
        }
        return false;
    }
};

