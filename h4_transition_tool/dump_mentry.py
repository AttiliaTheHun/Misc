#!/usr/bin/env python3
"""
dump_mentry.py - Dump mEntryDefinition arrays as hex, int32, and bitmap.

Usage:
    python3 dump_mentry.py transitions.json
    python3 dump_mentry.py transitions.json --class "land 1" --mcode 33
    python3 dump_mentry.py transitions.json --all-mcodes
"""

import argparse
import json
import struct
import sys

def load_json(path):
    with open(path) as f:
        return json.load(f)

def get_def_name(d):
    return "".join(chr(c) for c in d["mName"])

def get_def(data, name):
    return next((d for d in data["mDefinitionList"]
                 if get_def_name(d) == name), None)

def get_entry(defn, mcode):
    return next((e for e in defn["mEntryList"] if e["mCode"] == mcode), None)

def as_bytes(arr):
    """Convert the JSON int array to bytes (masking to unsigned)."""
    return bytes(v & 0xFF for v in arr)

def hexdump(data, width=16, prefix=""):
    lines = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hx = " ".join(f"{b:02x}" for b in chunk)
        hx = hx.ljust(width * 3 - 1)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{prefix}{off:04x}  {hx}  |{asc}|")
    return "\n".join(lines)

def int32_le(data, offset=0, count=None):
    """Interpret data[offset:] as little-endian int32s."""
    n = (len(data) - offset) // 4
    if count is not None:
        n = min(n, count)
    return list(struct.unpack_from(f"<{n}i", data, offset))

def int32_be(data, offset=0, count=None):
    n = (len(data) - offset) // 4
    if count is not None:
        n = min(n, count)
    return list(struct.unpack_from(f">{n}i", data, offset))

def render_bitmap(data, width_bits, on="#", off=".", prefix=""):
    bytes_per_row = (width_bits + 7) // 8
    rows = len(data) // bytes_per_row
    lines = [f"{prefix}Bitmap {width_bits} bits x {rows} rows "
             f"({len(data)} bytes, {len(data) - rows * bytes_per_row} leftover)"]
    for r in range(rows):
        row_bytes = data[r * bytes_per_row:(r + 1) * bytes_per_row]
        bits = ""
        for b in row_bytes:
            for i in range(8):
                bits += on if (b >> i) & 1 else off
        lines.append(f"{prefix}{bits[:width_bits]}")
    return "\n".join(lines)

def dump_one(defn, mcode, verbose=True):
    entry = get_entry(defn, mcode)
    name = get_def_name(defn)
    print("=" * 72)
    print(f"{name}   mCode {mcode}   "
          f"({len(entry['mEntryDefinition'])} values)")
    print("=" * 72)

    raw = as_bytes(entry["mEntryDefinition"])

    print("\n--- Raw bytes (hex) ---")
    print(hexdump(raw, prefix="  "))

    print("\n--- Raw values (decimal, as stored in JSON) ---")
    vals = entry["mEntryDefinition"]
    for i in range(0, len(vals), 16):
        print(f"  [{i:3d}] " + " ".join(f"{v:5d}" for v in vals[i:i+16]))

    print("\n--- As int32 little-endian (skip first byte) ---")
    if len(raw) > 1:
        ints = int32_le(raw, offset=1)
        print(f"  ({len(ints)} ints)")
        for i in range(0, len(ints), 8):
            print(f"  [{i:3d}] " + " ".join(f"{v:12d}" for v in ints[i:i+8]))

    print("\n--- As int32 little-endian (from byte 0) ---")
    ints = int32_le(raw, offset=0)
    print(f"  ({len(ints)} ints)")
    for i in range(0, len(ints), 8):
        print(f"  [{i:3d}] " + " ".join(f"{v:12d}" for v in ints[i:i+8]))

    if verbose:
        print("\n--- As bitmap 16 bits wide ---")
        print(render_bitmap(raw[1:], 16, prefix="  "))
        print("\n--- As bitmap 32 bits wide ---")
        print(render_bitmap(raw[1:], 32, prefix="  "))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("json_path")
    ap.add_argument("--class", dest="class_name", default="land 1")
    ap.add_argument("--mcode", type=int, default=None,
                    help="Specific mCode to dump. Omit to dump the first 3.")
    ap.add_argument("--all-mcodes", action="store_true",
                    help="Dump every mCode in the class (long).")
    ap.add_argument("--no-bitmap", action="store_true")
    args = ap.parse_args()

    data = load_json(args.json_path)
    defn = get_def(data, args.class_name)
    if defn is None:
        print(f"Definition {args.class_name!r} not found.", file=sys.stderr)
        sys.exit(1)

    if args.all_mcodes:
        mcodes = [e["mCode"] for e in defn["mEntryList"]]
    elif args.mcode is not None:
        mcodes = [args.mcode]
    else:
        mcodes = [e["mCode"] for e in defn["mEntryList"][:3]]

    for mc in mcodes:
        dump_one(defn, mc, verbose=not args.no_bitmap)
        print()

if __name__ == "__main__":
    main()