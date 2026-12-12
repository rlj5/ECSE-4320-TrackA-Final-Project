#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <utility>
#include <vector>

using Key = std::uint64_t;

inline Key mix(Key x) {
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

class Packed {
    unsigned width;
    Key mask;
    std::vector<Key> words;
public:
    Packed(std::size_t count, unsigned bits)
        : width(bits), mask((Key{1} << bits) - 1), words((count * bits + 63) / 64) {}

    std::uint16_t get(std::size_t index) const {
        std::size_t bit = index * width, word = bit / 64;
        unsigned shift = bit % 64;
        Key value = words[word] >> shift;
        if (shift + width > 64)
            value |= words[word + 1] << (64 - shift);
        return static_cast<std::uint16_t>(value & mask);
    }

    void set(std::size_t index, Key value) {
        std::size_t bit = index * width, word = bit / 64;
        unsigned shift = bit % 64;
        value &= mask;
        words[word] = (words[word] & ~(mask << shift)) | (value << shift);
        if (shift + width > 64) {
            unsigned low = 64 - shift;
            words[word + 1] = (words[word + 1] & ~(mask >> low)) | (value >> low);
        }
    }

    std::size_t bytes() const { return words.capacity() * sizeof(Key); }
};

struct alignas(64) BloomBlock {
    std::array<Key, 8> words{};
};

class BlockedBloom {
    std::vector<BloomBlock> blocks;
    int hashes;

    std::pair<unsigned, unsigned> offsets(Key key) const {
        Key h = mix(key ^ 0xc1d269116d073a11ULL);
        return {unsigned(h & 511), unsigned((h >> 16) & 511) | 1U};
    }

public:
    BlockedBloom(std::size_t size, int bits_per_key, int hashes)
        : blocks(std::max<std::size_t>(1, (size * bits_per_key + 511) / 512)), hashes(hashes) {}

    void insert(Key key) {
        BloomBlock& block = blocks[mix(key) % blocks.size()];
        auto [start, stride] = offsets(key);
        for (int i = 0; i < hashes; ++i) {
            unsigned bit = (start + i * stride) & 511;
            block.words[bit / 64] |= Key{1} << (bit % 64);
        }
    }

    bool contains(Key key) const {
        const BloomBlock& block = blocks[mix(key) % blocks.size()];
        auto [start, stride] = offsets(key);
        for (int i = 0; i < hashes; ++i) {
            unsigned bit = (start + i * stride) & 511;
            if ((block.words[bit / 64] & (Key{1} << (bit % 64))) == 0)
                return false;
        }
        return true;
    }
    std::size_t bytes() const { return blocks.capacity() * sizeof(BloomBlock); }
};

class XorFilter {
    std::size_t block;
    Key seed = 0, mask;
    Packed cells;

    std::array<std::uint32_t, 3> positions(Key key) const {
        Key h = key ^ seed;
        auto index = [this, h](Key salt, std::size_t segment) {
            return static_cast<std::uint32_t>(segment * block + mix(h ^ salt) % block);
        };
        return {index(0x14d137ULL, 0), index(0xe9ab71ULL, 1), index(0x64ccd3ULL, 2)};
    }

    Key fingerprint(Key key) const { return mix(key ^ seed ^ 0x6a9bbdULL) & mask; }

public:
    int retries = 0;
    XorFilter(std::size_t size, unsigned width)
        : block((size * 130 + 299) / 300 + 16), mask((Key{1} << width) - 1),
          cells(3 * block, width) {}

    void build(const std::vector<Key>& keys, Key build_seed) {
        struct Node { std::uint32_t degree = 0, items = 0; };
        using Peel = std::pair<std::uint32_t, std::uint32_t>;
        for (int attempt = 0; attempt < 12; ++attempt) {
            seed = mix(build_seed + attempt);
            std::vector<Node> nodes(3 * block);
            for (std::uint32_t item = 0; item < keys.size(); ++item) {
                for (auto index : positions(keys[item])) {
                    ++nodes[index].degree;
                    nodes[index].items ^= item;
                }
            }
            std::vector<std::uint32_t> queue;
            queue.reserve(nodes.size());
            for (std::uint32_t i = 0; i < nodes.size(); ++i)
                if (nodes[i].degree == 1)
                    queue.push_back(i);

            std::vector<Peel> order;
            order.reserve(keys.size());
            for (std::size_t front = 0; front < queue.size(); ++front) {
                auto index = queue[front];
                if (nodes[index].degree != 1)
                    continue;
                auto item = nodes[index].items;
                order.emplace_back(index, item);
                for (auto adjacent : positions(keys[item])) {
                    Node& node = nodes[adjacent];
                    node.items ^= item;
                    if (--node.degree == 1)
                        queue.push_back(adjacent);
                }
            }
            if (order.size() != keys.size())
                continue;

            for (auto it = order.rbegin(); it != order.rend(); ++it) {
                auto [index, item] = *it;
                Key value = fingerprint(keys[item]);
                for (auto adjacent : positions(keys[item]))
                    if (adjacent != index)
                        value ^= cells.get(adjacent);
                cells.set(index, value);
            }
            retries = attempt;
            return;
        }
        throw std::runtime_error("XOR filter failed to peel after 12 seeds");
    }

    bool contains(Key key) const {
        auto p = positions(key);
        return (cells.get(p[0]) ^ cells.get(p[1]) ^ cells.get(p[2])) == fingerprint(key);
    }
    std::size_t bytes() const { return cells.bytes(); }
};

inline std::size_t buckets_for(std::size_t min_slots) {
    std::size_t buckets = 2;
    while (buckets * 4 < min_slots)
        buckets *= 2;
    return buckets;
}

class CuckooFilter {
    static constexpr unsigned slots = 4, max_kicks = 128;
    std::size_t buckets;
    Key seed, fp_max;
    Packed cells;
    Key random;

    std::size_t other(std::size_t bucket, std::uint16_t fp) const {
        return bucket ^ ((mix(fp ^ seed ^ 0x45a34bULL) & (buckets - 1)) | 1);
    }

    std::pair<std::size_t, std::uint16_t> locate(Key key) const {
        Key h = mix(key ^ seed);
        auto fp = static_cast<std::uint16_t>(1 + mix(h ^ 0x82d11bULL) % fp_max);
        auto i = static_cast<std::size_t>(h & (buckets - 1));
        return {i, fp};
    }

    bool put(std::size_t bucket, std::uint16_t fp) {
        for (unsigned i = 0; i < slots; ++i) {
            auto index = slots * bucket + i;
            if (!cells.get(index)) {
                cells.set(index, fp);
                return true;
            }
        }
        return false;
    }

public:
    std::uint64_t kicks = 0;
    CuckooFilter(std::size_t buckets, unsigned width, Key seed)
        : buckets(buckets), seed(seed), fp_max((Key{1} << width) - 1),
          cells(buckets * slots, width), random(seed) {}

    bool insert(Key key) {
        auto [first, fp] = locate(key);
        auto second = other(first, fp);
        if (put(first, fp) || put(second, fp))
            return true;

        std::array<std::pair<std::size_t, std::uint16_t>, max_kicks> undo;
        random = mix(random);
        auto bucket = (random & 1) ? first : second;
        for (unsigned step = 0; step < max_kicks; ++step) {
            random = mix(random);
            auto index = bucket * slots + ((random >> 32) % slots);
            auto previous = cells.get(index);
            undo[step] = {index, previous};
            cells.set(index, fp);
            ++kicks;
            fp = previous;
            bucket = other(bucket, fp);
            if (put(bucket, fp))
                return true;
        }
        for (auto it = undo.rbegin(); it != undo.rend(); ++it)
            cells.set(it->first, it->second);
        return false;
    }

    bool contains(Key key) const {
        auto [first, fp] = locate(key);
        auto second = other(first, fp);
        for (unsigned i = 0; i < slots; ++i)
            if (cells.get(first * slots + i) == fp || cells.get(second * slots + i) == fp)
                return true;
        return false;
    }

    // Precondition: the caller knows the key is currently present.
    bool erase_known(Key key) {
        auto [first, fp] = locate(key);
        for (auto bucket : {first, other(first, fp)}) {
            for (unsigned i = 0; i < slots; ++i) {
                auto index = bucket * slots + i;
                if (cells.get(index) == fp) {
                    cells.set(index, 0);
                    return true;
                }
            }
        }
        return false;
    }

    std::size_t bytes() const { return cells.bytes(); }
    std::size_t capacity() const { return buckets * slots; }
};

