#!/usr/bin/env python3
"""
first_byte_histogram.py - Count the distribution of the first byte of every
mEntryDefinition array across all definitions in transitions.json.

Usage:
    python3 first_byte_histogram.py transitions.json
"""

import json
import sys
from collections import Counter, defaultdict

def load_json(path):
    with open(path) as f:
        return json.load(f)

def get_def_name(d):
    return "".join(chr(c) for c in d["mName"])

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 first_byte_histogram.py transitions.json")
        sys.exit(1)

    data = load_json(sys.argv[1])

    # Global histogram
    first_byte_global = Counter()

    # Per-class histogram (to see if different classes have different first bytes)
    first_byte_per_class = defaultdict(Counter)

    # Also count how many entries per class have a given first byte, and length
    length_histogram = Counter()

    total_entries = 0

    for d in data["mDefinitionList"]:
        name = get_def_name(d)
        for e in d["mEntryList"]:
            arr = e["mEntryDefinition"]
            if not arr:
                continue
            b = arr[0] & 0xFF
            first_byte_global[b] += 1
            first_byte_per_class[name][b] += 1
            length_histogram[len(arr)] += 1
            total_entries += 1

    print(f"Total entries scanned: {total_entries}")
    print(f"Classes: {len(first_byte_per_class)}")
    print()

    print("=" * 60)
    print("Global histogram of first byte")
    print("=" * 60)
    print(f"  {'byte':>6s}  {'count':>6s}  {'percent':>8s}  bar")
    for b in sorted(first_byte_global):
        count = first_byte_global[b]
        pct = 100.0 * count / total_entries
        bar = "#" * int(pct / 2)
        print(f"  0x{b:02x}  {count:6d}  {pct:7.2f}%  {bar}")

    print()
    print("=" * 60)
    print("Length histogram of mEntryDefinition arrays")
    print("=" * 60)
    for length in sorted(length_histogram):
        print(f"  length {length:4d}: {length_histogram[length]:5d} entries")

    print()
    print("=" * 60)
    print("First byte per class (non-zero only)")
    print("=" * 60)
    for name in sorted(first_byte_per_class):
        counts = first_byte_per_class[name]
        # Show only non-zero first-byte values
        nonzero = {b: c for b, c in counts.items() if b != 0}
        if nonzero:
            print(f"  {name:22s}  distinct={len(nonzero):2d}  "
                  f"values={sorted(nonzero.keys())}")
        else:
            print(f"  {name:22s}  distinct=0  (all first bytes are 0x00)")

    print()
    print("=" * 60)
    print("If first byte were a length prefix: how often does it match array length?")
    print("=" * 60)
    match = 0
    mismatch = 0
    off_by_one = 0
    for d in data["mDefinitionList"]:
        for e in d["mEntryList"]:
            arr = e["mEntryDefinition"]
            if not arr:
                continue
            b = arr[0] & 0xFF
            if b == len(arr):
                match += 1
            elif b == len(arr) - 1:
                off_by_one += 1
            else:
                mismatch += 1
    print(f"  first byte == length:       {match:6d}")
    print(f"  first byte == length - 1:   {off_by_one:6d}")
    print(f"  other:                      {mismatch:6d}")

main()