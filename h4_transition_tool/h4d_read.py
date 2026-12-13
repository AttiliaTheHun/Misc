#!/usr/bin/env python3
"""
h4d_read.py - Read a binary .h4d file and print its structure.

Usage:
    python3 h4d_read.py transitions.h4d
    python3 h4d_read.py transitions.h4d --mcode 33
"""

import argparse
import struct
import sys


def read_h4d(path):
    with open(path, "rb") as f:
        data = f.read()

    offset = 0

    def read_byte():
        nonlocal offset
        b = data[offset]; offset += 1
        return b

    def read_short():
        nonlocal offset
        v = struct.unpack_from("<H", data, offset)[0]; offset += 2
        return v

    def read_int():
        nonlocal offset
        v = struct.unpack_from("<i", data, offset)[0]; offset += 4
        return v

    num_classes = read_byte()
    classes = []
    for _ in range(num_classes):
        name_len = read_short()
        name = data[offset:offset+name_len].decode("ascii")
        offset += name_len
        num_entries = read_int()
        entries = []
        for _ in range(num_entries):
            code = read_int()
            dtype = read_byte()
            size = 160 if dtype == 0x01 else 544
            definition = data[offset:offset+size]
            offset += size
            entries.append({"mCode": code, "dtype": dtype,
                            "definition": definition})
        classes.append({"name": name, "entries": entries})
    return classes, offset


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--mcode", type=int, default=None,
                    help="Show the hex of a specific mCode's definition")
    ap.add_argument("--class-filter", default=None,
                    help="Only print entries for this class")
    ap.add_argument("--summary", action="store_true",
                    help="Only print class names and entry counts")
    args = ap.parse_args()

    classes, consumed = read_h4d(args.path)
    import os
    total = os.path.getsize(args.path)
    print(f"File: {args.path} ({total} bytes, consumed {consumed})")
    print(f"Classes: {len(classes)}")
    for c in classes:
        if args.class_filter and c["name"] != args.class_filter:
            continue
        print(f"\n  {c['name']!r}  ({len(c['entries'])} entries)")
        if args.summary:
            continue
        for e in c["entries"]:
            if args.mcode is not None and e["mCode"] != args.mcode:
                continue
            if args.mcode is not None:
                print(f"    mCode {e['mCode']}  dtype=0x{e['dtype']:02x}  "
                      f"len={len(e['definition'])}")
                for i in range(0, len(e["definition"]), 16):
                    chunk = e["definition"][i:i+16]
                    hx = " ".join(f"{b:02x}" for b in chunk)
                    print(f"      {i:03x}: {hx}")


if __name__ == "__main__":
    main()