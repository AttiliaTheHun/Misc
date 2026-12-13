#!/usr/bin/env python3
"""
h4d_write.py - Write a binary .h4d file.

Two input modes:
    - From JSON (the resource editor's export)
    - From an existing .h4d file (round-trip / patch an existing binary)

Usage:
    python3 h4d_write.py --from-json transitions.json out.h4d
    python3 h4d_write.py --from-h4d original.h4d out.h4d

Options:
    --blank-class NAME        Zero a class (may be rejected by editor)
    --blank-one-pixel NAME    Single alpha pixel, safe "blank"
    --mark-class  NAME        Replace with numbered marker. Repeat or comma-separate.
    --patch-entry CLASS MCODE KIND
"""

import argparse
import json
import struct
import sys


# --------------------------------------------------------------- patterns

def solid(dtype, value):
    size = 160 if dtype == 0x01 else 544
    return bytes([value] * size)


def one_pixel(dtype):
    size = 160 if dtype == 0x01 else 544
    buf = bytearray(size)
    buf[0] = 255
    return bytes(buf)


# 3x5 digit patterns
_DIGITS = {
    0: ["111","101","101","101","111"],
    1: ["010","110","010","010","111"],
    2: ["111","001","111","100","111"],
    3: ["111","001","111","001","111"],
    4: ["101","101","111","001","001"],
    5: ["111","100","111","001","111"],
    6: ["111","100","111","101","111"],
    7: ["111","001","001","001","001"],
    8: ["111","101","111","101","111"],
    9: ["111","101","111","001","111"],
}
# Hex digits A-F (drawn as 3x5, same as above)
_HEX = {
    10: ["111","101","111","101","101"],
    11: ["111","101","110","101","111"],
    12: ["111","100","100","100","111"],
    13: ["111","101","101","101","111"],
    14: ["111","100","111","100","111"],
    15: ["111","100","111","100","100"],
}


def numbered_pattern(dtype, number):
    w, h = (16, 10) if dtype == 0x01 else (32, 17)
    buf = bytearray(w * h)
    digit = _DIGITS.get(number) or _HEX.get(number) or _DIGITS[0]
    for y, row in enumerate(digit):
        for x, ch in enumerate(row):
            if ch == "1":
                buf[y * w + x] = 255
    return bytes(buf)


def red_square(dtype):
    w, h = (16, 10) if dtype == 0x01 else (32, 17)
    buf = bytearray(w * h)
    for y in range(h // 4, 3 * h // 4):
        for x in range(w // 4, 3 * w // 4):
            buf[y * w + x] = 255
    return bytes(buf)


# --------------------------------------------------------------- readers

def read_json(path):
    with open(path) as f:
        data = json.load(f)
    classes = []
    for d in data["mDefinitionList"]:
        name = "".join(chr(c) for c in d["mName"])
        entries = []
        for e in d["mEntryList"]:
            arr = e["mEntryDefinition"]
            dtype = arr[0]
            payload = bytes(v & 0xFF for v in arr[1:])
            entries.append({"mCode": e["mCode"], "dtype": dtype,
                            "definition": payload})
        classes.append({"name": name, "entries": entries})
    return classes


def read_h4d(path):
    with open(path, "rb") as f:
        data = f.read()
    offset = 0
    def u8():
        nonlocal offset
        v = data[offset]; offset += 1; return v
    def u16():
        nonlocal offset
        v = struct.unpack_from("<H", data, offset)[0]; offset += 2; return v
    def i32():
        nonlocal offset
        v = struct.unpack_from("<i", data, offset)[0]; offset += 4; return v

    num = u8()
    classes = []
    for _ in range(num):
        nlen = u16()
        name = data[offset:offset+nlen].decode("ascii"); offset += nlen
        nent = i32()
        entries = []
        for _ in range(nent):
            code = i32()
            dtype = u8()
            size = 160 if dtype == 0x01 else 544
            defn = data[offset:offset+size]; offset += size
            entries.append({"mCode": code, "dtype": dtype,
                            "definition": defn})
        classes.append({"name": name, "entries": entries})
    return classes


# --------------------------------------------------------------- writer

def write_h4d(classes, path):
    with open(path, "wb") as f:
        f.write(bytes([len(classes)]))
        for c in classes:
            name_bytes = c["name"].encode("ascii")
            f.write(struct.pack("<H", len(name_bytes)))
            f.write(name_bytes)
            f.write(struct.pack("<i", len(c["entries"])))
            for e in c["entries"]:
                f.write(struct.pack("<i", e["mCode"]))
                f.write(bytes([e["dtype"]]))
                f.write(e["definition"])


# --------------------------------------------------------------- mods

def apply_mods(classes, blank_zero, blank_onepx, mark_list, patches):
    """
    Returns a new list of classes with modifications applied.

    mark_list is a list of (class_name, digit) pairs.
    patches is a list of (class_name, mcode, kind) tuples.
    """
    mark_map = {name: digit for name, digit in mark_list}

    new_classes = []
    for c in classes:
        new_entries = []
        for e in c["entries"]:
            arr = bytearray(e["definition"])
            dtype = e["dtype"]

            # Priority: patch-entry > mark-class > blank-onepixel > blank-zero
            patch = next((p for p in patches
                          if p[0] == c["name"] and p[1] == e["mCode"]), None)
            if patch:
                kind = patch[2]
                if kind == "red":   arr = bytearray(red_square(dtype))
                elif kind == "zero": arr = bytearray(solid(dtype, 0))
                elif kind == "one":  arr = bytearray(solid(dtype, 255))
            elif c["name"] in mark_map:
                arr = bytearray(numbered_pattern(dtype, mark_map[c["name"]]))
            elif c["name"] in blank_onepx:
                arr = bytearray(one_pixel(dtype))
            elif c["name"] in blank_zero:
                arr = bytearray(solid(dtype, 0))

            new_entries.append({"mCode": e["mCode"], "dtype": dtype,
                                "definition": bytes(arr)})
        new_classes.append({"name": c["name"], "entries": new_entries})
    return new_classes


# --------------------------------------------------------------- main

def parse_class_list(values):
    """Accept --mark-class 'land 1,land 2' or repeated --mark-class."""
    out = []
    for v in values:
        for part in v.split(","):
            part = part.strip()
            if part:
                out.append(part)
    return out


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-json", metavar="PATH")
    src.add_argument("--from-h4d", metavar="PATH")
    ap.add_argument("out_path")

    ap.add_argument("--blank-zero", action="append", default=[], metavar="CLASS")
    ap.add_argument("--blank-one-pixel", action="append", default=[], metavar="CLASS")
    ap.add_argument("--mark-class", action="append", default=[], metavar="CLASSES",
                    help="Comma-separated or repeated. Classes are numbered 0..F in order.")
    ap.add_argument("--patch-entry", nargs=3, action="append", default=[],
                    metavar=("CLASS", "MCODE", "KIND"),
                    help="KIND: red / zero / one")
    args = ap.parse_args()

    if args.from_json:
        classes = read_json(args.from_json)
    else:
        classes = read_h4d(args.from_h4d)

    mark_names = parse_class_list(args.mark_class)
    mark_list = [(name, i) for i, name in enumerate(mark_names)]
    patches = [(cls, int(mcode), kind)
               for cls, mcode, kind in args.patch_entry]

    blank_zero = set(parse_class_list(args.blank_zero))
    blank_onepx = set(parse_class_list(args.blank_one_pixel))

    # Sanity check: every requested class exists
    existing = {c["name"] for c in classes}
    for name in mark_names + list(blank_zero) + list(blank_onepx):
        if name not in existing:
            print(f"WARN: class {name!r} not found in input", file=sys.stderr)

    new_classes = apply_mods(classes, blank_zero, blank_onepx, mark_list, patches)
    write_h4d(new_classes, args.out_path)

    import os
    print(f"Wrote {args.out_path} ({os.path.getsize(args.out_path)} bytes)")
    print(f"  Marked: {mark_names}")
    print(f"  Blanked (zero): {sorted(blank_zero)}")
    print(f"  Blanked (1px): {sorted(blank_onepx)}")
    print(f"  Patched: {len(patches)} entries")


if __name__ == "__main__":
    main()