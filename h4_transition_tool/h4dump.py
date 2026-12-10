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
import zlib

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
# ---------------------------------------------------------------- diagnose

def _read_u8(data, off):
    return data[off]

def _read_u16(data, off):
    return int.from_bytes(data[off:off+2], "little")

def _read_u32(data, off):
    return int.from_bytes(data[off:off+4], "little")

def _skip_string(data, off):
    """Skip a short-prefixed string (len + text). Returns new offset."""
    n = _read_u16(data, off)
    return off + 2 + n


def parse_campaign_header(raw, max_scan=65536):
    """
    Walk the campaign header per the format doc and return the offset of the
    first gzip magic (or None if not found within max_scan).

    The doc says the header ends with:
        short  number_of_maps
        int    size_of_each_map
    followed immediately by the first .gz blob.  Rather than trust every
    variable-length field to be correct (which is exactly what we're trying
    to diagnose), we walk as far as we can and then fall back to a raw scan
    for 1f 8b 08 from the current position.
    """
    if raw[:10] != b"H4CAMPAIGN":
        return None
    off = 10
    if len(raw) < off + 4:
        return None
    version = _read_u32(raw, off); off += 4
    if len(raw) < off + 1:
        return None
    is_campaign = _read_u8(raw, off); off += 1
    if is_campaign == 0:
        # single-scenario: gzip should start right here
        if raw[off:off+3] == b"\x1f\x8b\x08":
            return off
        # sometimes the byte isn't 0 even for single scenarios; fall through
    # Campaign-with-properties path. Walk it, but don't be strict: any
    # failure to match the expected structure makes us fall back to a scan.
    try:
        off += 2  # unknown short
        off = _skip_string(raw, off)                  # campaign name
        off = _skip_string(raw, off)                  # campaign description
        # heroes carried in
        if _read_u8(raw, off) == 1:
            off += 1
            n = _read_u16(raw, off); off += 2
            for _ in range(n):
                off = _skip_string(raw, off)
        else:
            off += 1
        # heroes carried out
        off += 1
        # unknown short
        off += 2
        # player-selects-position
        if _read_u8(raw, off) == 1:
            off += 1
            off = _skip_string(raw, off)
        else:
            off += 1
        # max human positions, first-player-human
        off += 2
        # first player block: hero portrait int, custom help byte
        off += 4
        # custom help settings? (we don't know the per-player block size,
        # so we can't safely walk N players; bail to the scan)
    except (IndexError, ValueError):
        pass
    # Fallback: scan forward from current position for gzip magic.
    scan_from = min(off, len(raw))
    idx = raw.find(b"\x1f\x8b\x08", scan_from, scan_from + max_scan)
    return idx if idx >= 0 else None


def diagnose_file(path):
    """
    Read a .h4c, find the first gzip blob, decompress it, and try to
    build an H4Map.  Report exactly what H4Map thought.
    """
    info = {"path": path, "kind": "unknown",
            "header_hex": "", "details": "", "extra": {}}
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        info["kind"] = "unreadable"; info["details"] = str(e)
        return info
    info["header_hex"] = raw[:32].hex()
    if not raw:
        info["kind"] = "empty"
        return info

    # Classify by the file-level header (before the gzip blob)
    if raw[:10] == b"H4CAMPAIGN":
        info["kind"] = "campaign-header"
        if len(raw) >= 14:
            info["extra"]["version"] = int.from_bytes(raw[10:14], "little")
        if len(raw) > 14:
            info["extra"]["is_campaign"] = raw[14]
    elif raw[:3] == b"\x1f\x8b\x08":
        info["kind"] = "bare-gz"
    else:
        # fall through to scan; unknown outer header
        idx = raw.find(b"\x1f\x8b\x08")
        if idx < 0:
            info["details"] = "no gzip magic found"
            return info
        info["kind"] = "gz-offset"
        info["extra"]["gz_offset"] = idx

    # Find gzip magic (either at offset 15 for single scenarios, or by scan)
    gz_off = raw.find(b"\x1f\x8b\x08")
    if gz_off < 0:
        info["details"] = "no gzip magic found"
        return info
    info["extra"]["gz_offset"] = gz_off

    try:
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        payload = d.decompress(raw[gz_off:])
        payload += d.flush()
    except zlib.error as e:
        info["details"] = f"gzip decompress error: {e}"
        return info
    info["extra"]["payload_start"] = payload[:16].hex()

    # The important bit: what does H4Map think?
    try:
        m = core.H4Map(payload)
    except Exception as e:
        info["details"] = f"{type(e).__name__}: {e}"
        info["extra"]["map_ok"] = False
        return info

    info["extra"]["map_ok"] = True
    info["extra"]["format"] = getattr(m, "format_name", "?")
    info["extra"]["size_code"] = m.size_code
    info["extra"]["grid_size"] = m.grid_size
    info["extra"]["levels"] = m.num_levels
    info["extra"]["header_unk"] = m.header_unknown.hex()
    info["extra"]["terrain_start"] = m.terrain_start
    info["extra"]["elevation_start"] = m.elevation_start
    info["extra"]["parse_warning"] = m.parse_warning
    if not m.parse_warning:
        info["kind"] = info["kind"] + "->ok"
    return info


def _fill_map_header(info, data, base):
    """Populate info['extra'] from a map header at `base` in `data`."""
    if len(data) < base + 11:
        info["details"] = "map header truncated"
        return
    sc = _read_u16(data, base + 4)
    info["extra"]["size_code"] = sc
    info["extra"]["grid_size"] = core.SIZE_TABLE.get(sc)
    info["extra"]["levels"] = data[base + 6]
    info["extra"]["header_unk"] = data[base + 7:base + 11].hex()
    if sc not in core.SIZE_TABLE:
        info["details"] = f"unknown size code 0x{sc:04x}"
    else:
        info["details"] = (
            f"size={core.SIZE_TABLE[sc]} "
            f"levels={data[base + 6]} "
            f"unk={data[base + 7:base + 11].hex()}")


def diagnose_folder(folder, quiet=False, max_files=None):
    print(f"Scanning {folder} for .h4c files ...\n")
    counts = {}
    interesting = []
    seen = 0
    for dirpath, _dirnames, filenames in os.walk(folder):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".h4c"):
                continue
            path = os.path.join(dirpath, fn)
            info = diagnose_file(path)
            counts[info["kind"]] = counts.get(info["kind"], 0) + 1
            if info["kind"] not in ("campaign->map", "map", "gz->map"):
                interesting.append(info)
                if not quiet:
                    _print_info(info)
            seen += 1
            if max_files is not None and seen >= max_files:
                break
        if max_files is not None and seen >= max_files:
            break
    
    print(f"\nSummary (scanned {seen} file(s)):")
    for k in sorted(counts):
        print(f"  {k:20s}  {counts[k]}")

    if interesting:
        print(f"\nNon-map files ({len(interesting)}):")
        for info in interesting:
            _print_info(info)


def _print_info(info):
    #print(f"  [{info['kind']}] {info['path']}")
    #print(f"      header:  {info['header_hex']}")
    e = info["extra"]
 #   if "version" in e:
     #   print(f"      version: {e['version']}  is_campaign={e['is_campaign']}")
  #  if "gz_offset" in e:
    #    print(f"      gz offset: 0x{e['gz_offset']:x}")
   # if "payload_start" in e:
      #  print(f"      payload:   {e['payload_start']}  "
      #        f"(len >= {e['payload_len_at_least']})")
   # if "size_code" in e:
      #  print(f"      map:       size_code=0x{e['size_code']:04x} "
      #        f"grid={e['grid_size']} levels={e['levels']} "
      #        f"unk={e.get('header_unk', '?')}")
 #   if info["details"]:
       # print(f"      details:   {info['details']}")
    print(f"{e['payload_start'][:8]}");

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

    if args.diagnose:
        diagnose_folder(args.folder, quiet=args.quiet,
                        max_files=args.max_files)
        return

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

    if args.summary:
        print_summary(all_rows, tiles_considered)
        return

    write_csv(all_rows, args.out)
    print(f"\nWrote {len(all_rows)} rows to {args.out}")
    print_summary(all_rows, tiles_considered)


if __name__ == "__main__":
    main()