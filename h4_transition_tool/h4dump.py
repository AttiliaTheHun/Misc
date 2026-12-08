#!/usr/bin/env python3
"""
h4dump.py - Dump every overlapped tile across many HoMM4 single-scenario maps.

Walks a folder of .h4c files (skipping campaigns), parses them with h4core,
and writes a long-format CSV: one row per terrain or road overlap.

Usage:
    python3 h4dump.py path/to/folder --out dump.csv
    python3 h4dump.py path/to/folder --out dump.csv --level 0
    python3 h4dump.py path/to/folder --summary
    python3 h4dump.py path/to/folder --out dump.csv \\
        --base-terrain 0x0101 --code 0x0106 --kind terrain

Options:
    --out PATH           CSV output path.  Omit with --summary to skip CSV.
    --level N            Restrict to level N (0 or 1).  Default: all levels.
    --kind terrain|road  Restrict to one intersection kind.
    --base-terrain HEX   Only rows whose base terrain equals HEX (e.g. 0x0101).
    --code HEX           Only rows whose intruding code equals HEX.
    --mask HEX           Only rows whose mask short equals HEX.
    --sub HEX            Only rows whose sub byte equals HEX.
    --summary            Don't write a CSV; only print the summary.
    --quiet              Suppress per-file progress.
    --max-files N        Stop after N maps (for quick smoke tests).
"""

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict

import h4core as core


# ---------------------------------------------------------------- folder walk

def iter_single_scenario_files(folder, quiet=False, max_files=None):
    """Yield path for each non-campaign .h4c under folder."""
    seen = 0
    for dirpath, _dirnames, filenames in os.walk(folder):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".h4c"):
                continue
            path = os.path.join(dirpath, fn)
            try:
                with open(path, "rb") as f:
                    head = f.read(10)
            except OSError as e:
                print(f"  skip {path}: {e}", file=sys.stderr)
                continue
            yield path
            seen += 1
            if max_files is not None and seen >= max_files:
                return


# ---------------------------------------------------------------- filtering

def parse_hex(s):
    return int(s, 0)


def make_filter(args):
    bt = parse_hex(args.base_terrain) if args.base_terrain else None
    cd = parse_hex(args.code)        if args.code        else None
    mk = parse_hex(args.mask)        if args.mask        else None
    sb = parse_hex(args.sub)         if args.sub         else None

    def keep(row):
        if args.kind and row["kind"] != args.kind: return False
        if bt is not None and row["base_terrain"] != bt: return False
        if cd is not None and row["code"] != cd: return False
        if mk is not None and row["mask"] != mk: return False
        if sb is not None and row["sub"] != sb: return False
        return True
    return keep


# ---------------------------------------------------------------- loading

def load_maps(paths, level, quiet=False):
    """Yield (path, H4Map) for each parsable single-scenario file."""
    for path in paths:
        try:
            h4c = core.H4CFile(path)
        except Exception as e:
            print(f"  skip {path}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
#        if h4c.is_campaign:
#            if not quiet:
#                print(f"  skip (campaign header): {path}", file=sys.stderr)
#            continue
        if len(h4c.blobs) != 1:
            if not quiet:
                print(f"  skip ({len(h4c.blobs)} blobs, not single-scenario): "
                      f"{path}", file=sys.stderr)
            continue
        blob = h4c.blobs[0]
        if blob.map is None:
            print(f"  skip (parse error): {path}: {blob.map_error}",
                  file=sys.stderr)
            continue
        blob.map.path = path
        yield path, blob.map


# ---------------------------------------------------------------- CSV

COLUMNS = [
    "map_path", "level", "tile_index", "row", "col", "u", "v",
    "kind", "code", "code_name", "mask", "mcode", "sub",
    "base_terrain", "base_name", "road_type", "cave_stone",
    "n_terrain_overlaps", "n_road_overlaps",
]

def write_csv(rows, path):
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})


# ---------------------------------------------------------------- summary

def print_summary(rows, total_tiles_considered=None):
    n = len(rows)
    print(f"\nTotal overlap rows: {n}")
    if total_tiles_considered is not None:
        print(f"Tiles considered:   {total_tiles_considered}")
    if not n:
        return

    # by kind
    by_kind = Counter(r["kind"] for r in rows)
    print("\nBy kind:")
    for k, v in by_kind.most_common():
        print(f"  {k:8s} {v:8d}")

    # sub ranges, split by kind
    print("\nsub byte distribution:")
    for kind in sorted(by_kind):
        subs = Counter(r["sub"] for r in rows if r["kind"] == kind)
        print(f"  [{kind}] {len(subs)} distinct sub values:")
        for s in sorted(subs):
            print(f"    sub=0x{s:02x}  count={subs[s]}")

    # distinct sub values per (kind, mask)
    print("\nDistinct sub values per mask (top 20 masks by row count):")
    per_mask = defaultdict(Counter)
    for r in rows:
        per_mask[(r["kind"], r["mask"])][r["sub"]] += 1
    ranked = sorted(per_mask.items(),
                    key=lambda kv: sum(kv[1].values()), reverse=True)[:20]
    for (kind, mask), subs in ranked:
        keys = sorted(subs)
        total = sum(subs.values())
        print(f"  {kind:7s} mask=0x{mask:04x} "
              f"(mcode={core.short_to_mcode(mask)})  "
              f"n={total}  sub values: {[f'0x{k:02x}' for k in keys]}")

    # terrain pairs
    print("\nTop 20 (base -> intruding) terrain pairs:")
    pairs = Counter((r["base_name"], r["code_name"])
                    for r in rows if r["kind"] == "terrain")
    for (b, i), c in pairs.most_common(20):
        print(f"  {b:22s} -> {i:22s}  {c}")

    # masks not in any transition definition
    # (only if we can load transitions; we don't here, so skip)

    # sub in road vs terrain
    print("\nsub values by kind (histogram):")
    subs_by_kind = defaultdict(Counter)
    for r in rows:
        subs_by_kind[r["kind"]][r["sub"]] += 1
    for kind in sorted(subs_by_kind):
        s = subs_by_kind[kind]
        lo, hi = min(s), max(s)
        print(f"  {kind:8s}  min=0x{lo:02x}  max=0x{hi:02x}  "
              f"distinct={len(s)}")


# ---------------------------------------------------------------- diagnose

def diagnose_file(path):
    """
    Read the first chunk of a file and classify it.
    Returns a dict with: path, kind, header_hex, details (str or None),
    extra (dict of informative values).
    """
    info = {"path": path, "kind": "unknown",
            "header_hex": "", "details": "", "extra": {}}
    try:
        with open(path, "rb") as f:
            head = f.read(64)
    except OSError as e:
        info["kind"] = "unreadable"
        info["details"] = str(e)
        return info

    info["header_hex"] = head[:32].hex()
    if not head:
        info["kind"] = "empty"
        return info

    if head[:10] == b"H4CAMPAIGN":
        info["kind"] = "campaign"
        if len(head) >= 14:
            ver = int.from_bytes(head[10:14], "little")
            info["extra"]["version"] = ver
        return info

    if head[:4] == b"\x1d\x00\x02\x00":
        info["kind"] = "map"
        if len(head) >= 11:
            size_code = int.from_bytes(head[4:6], "little")
            levels = head[6]
            unk = head[7:11].hex()
            info["extra"]["size_code"] = size_code
            info["extra"]["grid_size"] = core.SIZE_TABLE.get(size_code)
            info["extra"]["levels"] = levels
            info["extra"]["header_unk"] = unk
            if size_code not in core.SIZE_TABLE:
                info["details"] = f"unknown size code 0x{size_code:04x}"
            else:
                info["details"] = (f"size={core.SIZE_TABLE[size_code]} "
                                   f"levels={levels} unk={unk}")
        return info

    if head[:3] == b"\x1f\x8b\x08":
        info["kind"] = "gz"
        try:
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            payload = d.decompress(head) + d.flush()
        except zlib.error as e:
            info["details"] = f"gzip decompress error: {e}"
            return info
        if payload[:4] == b"\x1d\x00\x02\x00":
            info["details"] = "gz payload is a map (1d 00 02 00)"
            if len(payload) >= 11:
                sc = int.from_bytes(payload[4:6], "little")
                info["extra"]["size_code"] = sc
                info["extra"]["grid_size"] = core.SIZE_TABLE.get(sc)
        elif payload[:10] == b"H4CAMPAIGN":
            info["details"] = "gz payload is a campaign header"
        else:
            info["details"] = f"gz payload starts with {payload[:16].hex()}"
        return info

    # Fallback: try to find a gzip magic anywhere in the first 64 bytes
    for i in range(len(head) - 2):
        if head[i:i+3] == b"\x1f\x8b\x08":
            info["details"] = f"gz magic at offset {i}"
            info["kind"] = "gz-offset"
            return info

    info["details"] = "unrecognised header"
    return info


def diagnose_folder(folder, quiet=False, max_files=None):
    """Walk folder, classify each .h4c, print a summary. No CSV written."""
    print(f"Scanning {folder} for .h4c files ...\n")
    counts = {"map": 0, "campaign": 0, "gz": 0, "gz-offset": 0,
              "unknown": 0, "empty": 0, "unreadable": 0}
    unknown_examples = []
    seen = 0
    for dirpath, _dirnames, filenames in os.walk(folder):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".h4c"):
                continue
            path = os.path.join(dirpath, fn)
            info = diagnose_file(path)
            counts[info["kind"]] = counts.get(info["kind"], 0) + 1
            if info["kind"] in ("unknown", "gz", "gz-offset", "unreadable"):
                unknown_examples.append(info)
                if not quiet:
                    print(f"  [{info['kind']:10s}] {path}")
                    print(f"      header: {info['header_hex']}")
                    if info["details"]:
                        print(f"      {info['details']}")
            seen += 1
            if max_files is not None and seen >= max_files:
                break
        if max_files is not None and seen >= max_files:
            break

    print(f"\nSummary (scanned {seen} file(s)):")
    for k, v in counts.items():
        if v:
            print(f"  {k:10s}  {v}")

    if unknown_examples:
        print(f"\nNon-map files ({len(unknown_examples)}):")
        for info in unknown_examples:
            extra = ""
            if "version" in info["extra"]:
                extra = f" version={info['extra']['version']}"
            elif "size_code" in info["extra"]:
                extra = (f" size=0x{info['extra']['size_code']:04x}"
                         f" grid={info['extra'].get('grid_size')}"
                         f" levels={info['extra'].get('levels')}")
            print(f"  {info['kind']:10s}{extra}  {info['path']}")
            print(f"      header: {info['header_hex']}")
            if info["details"]:
                print(f"      {info['details']}")

# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="Folder to scan recursively for .h4c files")
    ap.add_argument("--out", help="CSV output path (omit with --summary)")
    ap.add_argument("--level", type=int, default=None, choices=[0, 1])
    ap.add_argument("--kind", choices=["terrain", "road"], default=None)
    ap.add_argument("--base-terrain", help="e.g. 0x0101")
    ap.add_argument("--code", help="e.g. 0x0106")
    ap.add_argument("--mask", help="e.g. 0x0064")
    ap.add_argument("--sub", help="e.g. 0x02")
    ap.add_argument("--diagnose", action="store_true",
                help="Print headers of files that fail to parse; no CSV")
    ap.add_argument("--summary", action="store_true",
                    help="Print summary only; do not write CSV")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--max-files", type=int, default=None)
    args = ap.parse_args()

    if not args.summary and not args.out and not args.diagnose:
        ap.error("--out is required unless --summary is given")

    keep = make_filter(args)

    paths = list(iter_single_scenario_files(args.folder,
                                           quiet=args.quiet,
                                           max_files=args.max_files))
    if not args.quiet:
        print(f"Found {len(paths)} single-scenario .h4c file(s).")

    all_rows = []
    maps_ok = 0
    maps_skipped = 0
    tiles_considered = 0

    for path, m in load_maps(paths, args.level, quiet=args.quiet):
        maps_ok += 1
        if not args.quiet:
            print(f"  {path}")
        levels = [args.level] if args.level is not None else range(len(m.levels))
        for lvl in levels:
            if 0 <= lvl < len(m.levels):
                tiles_considered += len(m.levels[lvl])
        for row in core.iter_overlaps(m, level=args.level):
            if keep(row):
                all_rows.append(row)

    maps_skipped = len(paths) - maps_ok
    if not args.quiet:
        print(f"Parsed {maps_ok} map(s), skipped {maps_skipped}.")

    if args.diagnose:
        diagnose_folder(args.folder, quiet=args.quiet,
                        max_files=args.max_files)
        return

    if args.summary:
        print_summary(all_rows, tiles_considered)
        return

    write_csv(all_rows, args.out)
    print(f"\nWrote {len(all_rows)} rows to {args.out}")
    print_summary(all_rows, tiles_considered)


if __name__ == "__main__":
    main()