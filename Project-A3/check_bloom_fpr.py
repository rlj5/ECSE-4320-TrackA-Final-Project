"""Independently replay A3's one-million-key blocked Bloom accuracy tests."""
import argparse
import csv
from pathlib import Path

import numpy as np


def mix(values):
    values = np.asarray(values, dtype=np.uint64) + np.uint64(0x9e3779b97f4a7c15)
    values = (values ^ (values >> 30)) * np.uint64(0xbf58476d1ce4e5b9)
    values = (values ^ (values >> 27)) * np.uint64(0x94d049bb133111eb)
    return values ^ (values >> 31)


def positions(blocks, keys):
    offsets = mix(keys ^ np.uint64(0xc1d269116d073a11))
    return mix(keys) % blocks, offsets & 511, ((offsets >> 16) & 511) | 1


def pattern_id(block, start, stride, hashes):
    reverse_start = (start + (hashes - 1) * stride) & 511
    reverse_stride = (512 - stride) & 511
    return (block << 18) | np.minimum((start << 9) | stride,
                                     (reverse_start << 9) | reverse_stride)


def replay(row):
    keys, negatives, width, hashes, seed = (
        int(row[field]) for field in ("n", "negative_trials", "width", "hashes", "seed")
    )
    ids = np.arange(keys + negatives, dtype=np.uint64)
    values = mix(ids ^ mix([seed])[0])
    blocks = (keys * width + 511) // 512
    block, start, stride = positions(blocks, values)
    table = np.zeros(blocks * 8, dtype=np.uint64)
    accepted = np.ones(negatives, dtype=bool)
    for probe in range(hashes):
        bit = (start[:keys] + probe * stride[:keys]) & 511
        np.bitwise_or.at(table, 8 * block[:keys] + bit // 64, np.uint64(1) << (bit % 64))
    for probe in range(hashes):
        bit = (start[keys:] + probe * stride[keys:]) & 511
        accepted &= ((table[8 * block[keys:] + bit // 64] >> (bit % 64)) & 1) != 0

    patterns = pattern_id(block, start, stride, hashes)
    aliases = np.isin(patterns[keys:], patterns[:keys])
    if np.any(aliases & ~accepted):
        raise RuntimeError("A complete shared probe sequence did not hit its block")
    return int(accepted.sum()), int(aliases.sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lookup_csv", type=Path)
    args = parser.parse_args()
    widths = (12, 24, 32)
    with args.lookup_csv.open(newline="") as source:
        rows = [r for r in csv.DictReader(source)
                if r["filter"] == "bloom" and int(r["n"]) == 1_000_000
                and int(r["width"]) in widths and r["negative_pct"] == "0"]
    if {int(row["width"]) for row in rows} != set(widths):
        parser.error("Expected full-run Bloom rows at 12, 24, and 32 bits per key")

    print("Width | False positives (replay) | False positives (CSV) | Shared probe sequences")
    for width in widths:
        actual = recorded = aliases = 0
        for row in rows:
            if int(row["width"]) != width:
                continue
            false_positives, shared_sequences = replay(row)
            expected = int(row["false_positives"])
            if false_positives != expected:
                raise RuntimeError(f"Mismatch at width {width}, seed {row['seed']}: "
                                   f"replayed {false_positives}, CSV has {expected}")
            actual += false_positives
            recorded += expected
            aliases += shared_sequences
        print(f"{width} | {actual} | {recorded} | {aliases}")


if __name__ == "__main__":
    main()
