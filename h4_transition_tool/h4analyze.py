#!/usr/bin/env python3
"""
h4analyse.py - Structural analysis of the h4dump.csv produced by h4dump.py.

Usage:
    python3 h4analyse.py dump.csv --all
    python3 h4analyse.py dump.csv --mask-sub
    python3 h4analyse.py dump.csv --pairs
    python3 h4analyse.py dump.csv --road-vs-terrain
    python3 h4analyse.py dump.csv --quadrants
    python3 h4analyse.py dump.csv --layer
    python3 h4analyse.py dump.csv --missing --transitions transitions.json
    python3 h4analyse.py dump.csv --overview

All output is plain text on stdout.  Combine with > file to keep it.
"""

import argparse
import csv
import sys
from collections import Counter, defaultdict

import h4core as core


# ---------------------------------------------------------------- loading

def load_rows(path):
    """
    Load CSV rows, coercing numeric columns to int.

    Rows where any numeric column fails to parse are skipped with a
    warning (up to 5 examples printed to stderr).  This is more useful
    than silently leaving a value as str, which then blows up later in
    min()/max()/comparisons.
    """
    numeric = ("level", "tile_index", "row", "col", "u", "v",
               "code", "mask", "mcode", "sub",
               "base_terrain", "road_type", "cave_stone",
               "n_terrain_overlaps", "n_road_overlaps")
    skipped = 0
    examples = []
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for lineno, row in enumerate(reader, start=2):  # 2 = first data row
            bad = None
            for k in numeric:
                v = row.get(k, "")
                if v is None or v == "":
                    bad = (k, v); break
                try:
                    row[k] = int(v)
                except ValueError:
                    bad = (k, v); break
            if bad:
                skipped += 1
                if len(examples) < 5:
                    examples.append((lineno, bad[0], bad[1],
                                     {k: row.get(k) for k in ("kind", "mask", "sub")}))
                continue
            yield row
    if skipped:
        print(f"WARNING: skipped {skipped} malformed row(s) in {path}",
              file=sys.stderr)
        for lineno, key, val, ctx in examples:
            print(f"  line {lineno}: column '{key}' = {val!r}  ({ctx})",
                  file=sys.stderr)


# ---------------------------------------------------------------- helpers

def mcode_digits(mcode):
    """mCode (decimal base-4 digits) -> tuple of ints, e.g. 1003 -> (1,0,0,3)."""
    if mcode is None:
        return ()
    s = str(int(mcode)).zfill(4)   # pad with leading zeros
    return tuple(int(ch) for ch in s)


def quadrant_set(mcode):
    """Which quadrants are non-zero in the mask.  Empty string = none."""
    names = ("TL", "TR", "BL", "BR")
    ds = mcode_digits(mcode)
    if len(ds) != 4:
        return "?"
    return ",".join(names[i] for i in range(4) if ds[i] != 0) or "(none)"


def header(title):
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


# ---------------------------------------------------------------- overview

def overview(rows):
    header(f"Overview ({len(rows)} overlap rows)")
    by_kind = Counter(r["kind"] for r in rows)
    for k, v in by_kind.most_common():
        print(f"  kind={k:8s} rows={v}")
    print(f"  distinct maps:      {len(set(r['map_path'] for r in rows))}")
    print(f"  distinct base terr: {len(set(r['base_terrain'] for r in rows))}")
    print(f"  distinct intr code: {len(set(r['code'] for r in rows))}")
    print(f"  distinct masks:     {len(set(r['mask'] for r in rows))}")
    print(f"  distinct sub:       {len(set(r['sub'] for r in rows))}  "
          f"(range 0x{min(r['sub'] for r in rows):02x}.."
          f"0x{max(r['sub'] for r in rows):02x})")


# ---------------------------------------------------------------- mask-sub

def mask_sub(rows):
    header("(mask, sub) co-occurrence")

    per_mask = defaultdict(Counter)   # mask -> Counter(sub)
    for r in rows:
        per_mask[r["mask"]][r["sub"]] += 1

    total = sum(sum(c.values()) for c in per_mask.values())
    print(f"  {len(per_mask)} distinct masks, {total} rows total\n")

    # Per-mask table, sorted by total rows.
    ranked = sorted(per_mask.items(),
                    key=lambda kv: sum(kv[1].values()), reverse=True)

    print("  Per-mask sub ranges (top 50 masks by row count):")
    print(f"  {'mcode':>6s} {'mask':>8s} {'n':>7s}  "
          f"{'subs (count)':<40s}  contiguous?")
    for mask, subs in ranked[:50]:
        n = sum(subs.values())
        keys = sorted(subs)
        lo, hi = keys[0], keys[-1]
        contig = (hi - lo + 1) == len(keys)
        sub_str = ", ".join(f"0x{k:02x}({subs[k]})" for k in keys)
        if len(sub_str) > 40:
            sub_str = sub_str[:37] + "..."
        print(f"  {core.short_to_mcode(mask):>6d} 0x{mask:04x} {n:7d}  "
              f"{sub_str:<40s}  {'yes' if contig else 'NO'}")

    # Aggregate: how many masks are contiguous?
    noncontig = [m for m, s in per_mask.items()
                 if (max(s) - min(s) + 1) != len(s)]
    print(f"\n  Contiguity: {len(per_mask) - len(noncontig)} / "
          f"{len(per_mask)} masks have contiguous sub ranges")
    if noncontig:
        print(f"  Non-contiguous masks: "
              f"{[f'0x{m:04x}' for m in noncontig[:20]]}"
              f"{'...' if len(noncontig) > 20 else ''}")

    # Distribution of "how many distinct sub values per mask".
    dist = Counter(len(s) for s in per_mask.values())
    print("\n  Masks grouped by number of distinct sub values:")
    for k in sorted(dist):
        print(f"    {k:3d} sub value(s): {dist[k]} mask(s)")

    # Distribution of global sub values.
    global_subs = Counter(r["sub"] for r in rows)
    print("\n  Global sub value histogram:")
    lo, hi = min(global_subs), max(global_subs)
    for s in range(lo, hi + 1):
        c = global_subs.get(s, 0)
        bar = "#" * int(60 * c / max(global_subs.values()))
        print(f"    0x{s:02x}  {c:6d}  {bar}")


def mask_stability(rows):
    header("Sub vocabulary stability per mask")
    per_mask_per_map = defaultdict(lambda: defaultdict(set))
    for r in rows:
        if r["kind"] != "terrain":
            continue
        per_mask_per_map[r["mask"]][r["map_path"]].add(r["sub"])
    # For the 20 most common masks
    common = sorted(per_mask_per_map.items(),
                    key=lambda kv: len(kv[1]), reverse=True)[:20]
    for mask, by_map in common:
        sets = [frozenset(s) for s in by_map.values()]
        union = frozenset().union(*sets)
        intersection = frozenset(sets[0]).intersection(*sets[1:]) \
            if len(sets) > 1 else sets[0]
        stable = (union == intersection)
        print(f"  mask=0x{mask:04x}  "
              f"{len(by_map)} maps  union={sorted(union)}  "
              f"{'STABLE' if stable else 'varies'}")

# ---------------------------------------------------------------- pairs

def pairs(rows):
    header("Per (base, code) terrain pair")

    per_pair = defaultdict(Counter)   # (base, code) -> Counter(sub)
    pair_masks = defaultdict(set)     # (base, code) -> set(mask)
    for r in rows:
        if r["kind"] != "terrain":
            continue
        key = (r["base_terrain"], r["code"])
        per_pair[key][r["sub"]] += 1
        pair_masks[key].add(r["mask"])

    print(f"  {len(per_pair)} distinct (base, intruding) terrain pairs\n")
    print(f"  {'base':>22s}  {'code':>22s} {'n':>7s}  "
          f"{'sub range':<16s} {'#masks':>6s}")
    for (b, c), subs in sorted(per_pair.items(),
                              key=lambda kv: sum(kv[1].values()),
                              reverse=True):
        n = sum(subs.values())
        lo, hi = min(subs), max(subs)
        print(f"  {core.TERRAIN_NAMES.get(b, hex(b)):>22s}  "
              f"{core.TERRAIN_NAMES.get(c, hex(c)):>22s} "
              f"{n:7d}  0x{lo:02x}..0x{hi:02x}    "
              f"{len(pair_masks[(b, c)]):6d}")

    # Do all pairs use the same mask set?
    print("\n  Mask-set comparison across pairs:")
    all_masks = set()
    for ms in pair_masks.values():
        all_masks |= ms
    print(f"    Union of all masks across pairs: {len(all_masks)}")
    identical = all(ms == all_masks for ms in pair_masks.values())
    print(f"    Every pair uses the full mask set: "
          f"{'YES' if identical else 'NO'}")
    if not identical:
        # Show the pair with fewest masks and what it's missing.
        smallest = min(pair_masks.items(), key=lambda kv: len(kv[1]))
        missing = all_masks - smallest[1]
        print(f"    Pair with fewest masks: "
              f"{core.TERRAIN_NAMES.get(smallest[0][0], hex(smallest[0][0]))}"
              f" -> {core.TERRAIN_NAMES.get(smallest[0][1], hex(smallest[0][1]))}"
              f"  ({len(smallest[1])} masks, missing {len(missing)})")
        # How many pairs share each mask?
        mask_pairs = defaultdict(int)
        for ms in pair_masks.values():
            for m in ms:
                mask_pairs[m] += 1
        rare = sorted(mask_pairs.items(), key=lambda kv: kv[1])
        print(f"    Masks used by only one pair: "
              f"{sum(1 for _, c in rare if c == 1)}")
        print(f"    Most-common mask is used by {rare[-1][1]} pairs; "
              f"least-common by {rare[0][1]}")

    # Sub-set comparison: does each pair have its own sub range?
    print("\n  Sub-range comparison across pairs (does (A,B) use "
          "different subs than (A,C)?):")
    global_subs = set()
    for subs in per_pair.values():
        global_subs |= set(subs)
    print(f"    Union of all sub values across pairs: "
          f"{len(global_subs)} "
          f"(0x{min(global_subs):02x}..0x{max(global_subs):02x})")
    for (b, c), subs in sorted(per_pair.items(),
                              key=lambda kv: sum(kv[1].values()),
                              reverse=True)[:10]:
        only_here = set(subs) - (global_subs - set(subs))
        # (above computes nothing meaningful; just show the set)
        print(f"    {core.TERRAIN_NAMES.get(b, hex(b)):>22s} -> "
              f"{core.TERRAIN_NAMES.get(c, hex(c)):>22s}  subs="
              f"{[f'0x{s:02x}' for s in sorted(subs)]}")

def pair_shapes(rows, top_n=20):
    header("Per-pair (mask, sub) shape vocabulary")
    per_pair = defaultdict(Counter)
    for r in rows:
        if r["kind"] != "terrain":
            continue
        key = (r["base_terrain"], r["code"])
        per_pair[key][(r["mask"], r["sub"])] += 1
    # Rank by total row count
    ranked = sorted(per_pair.items(),
                    key=lambda kv: sum(kv[1].values()), reverse=True)[:top_n]
    for (b, c), combos in ranked:
        subs = sorted({s for (_m, s) in combos})
        masks = sorted({m for (m, _s) in combos})
        print(f"\n  {core.TERRAIN_NAMES.get(b, hex(b)):>20s} -> "
              f"{core.TERRAIN_NAMES.get(c, hex(c)):>20s}")
        print(f"    rows={sum(combos.values())}  "
              f"{len(masks)} masks  {len(subs)} subs  "
              f"{len(combos)} (mask,sub) pairs")
        print(f"    subs: {[f'0x{s:02x}' for s in subs]}")
        # How many subs per mask?
        mask_subs = defaultdict(set)
        for (m, s) in combos:
            mask_subs[m].add(s)
        counts = Counter(len(v) for v in mask_subs.values())
        print(f"    masks grouped by #subs: {dict(counts)}")


# ---------------------------------------------------------------- road vs terrain

def road_vs_terrain(rows):
    header("Road vs terrain sub values")

    by_kind = defaultdict(Counter)
    for r in rows:
        by_kind[r["kind"]][r["sub"]] += 1

    for kind in sorted(by_kind):
        c = by_kind[kind]
        print(f"\n  [{kind}] {len(c)} distinct sub values, "
              f"{sum(c.values())} rows total")
        for s in sorted(c):
            print(f"    0x{s:02x}  {c[s]:7d}")

    t = by_kind.get("terrain", Counter())
    r = by_kind.get("road", Counter())
    t_set, r_set = set(t), set(r)
    print("\n  Set comparison:")
    print(f"    terrain-only subs: "
          f"{[f'0x{s:02x}' for s in sorted(t_set - r_set)]}")
    print(f"    road-only subs:    "
          f"{[f'0x{s:02x}' for s in sorted(r_set - t_set)]}")
    print(f"    shared subs:       "
          f"{[f'0x{s:02x}' for s in sorted(t_set & r_set)]}")


# ---------------------------------------------------------------- quadrants

def quadrants(rows):
    header("Sub by quadrant pattern")

    # Group by the set of non-zero quadrants in the mask, then by kind,
    # then look at the sub distribution.
    by_quad = defaultdict(Counter)
    for r in rows:
        qs = quadrant_set(r["mcode"])
        by_quad[(r["kind"], qs)][r["sub"]] += 1

    print(f"  {len(by_quad)} distinct (kind, quadrant-set) combos\n")
    print(f"  {'kind':8s} {'quadrants':<16s} {'n':>7s}  sub values")
    for (kind, qs), subs in sorted(by_quad.items(),
                                   key=lambda kv: sum(kv[1].values()),
                                   reverse=True):
        n = sum(subs.values())
        sub_str = ", ".join(f"0x{s:02x}" for s in sorted(subs))
        print(f"  {kind:8s} {qs:<16s} {n:7d}  {sub_str}")

    # Do any sub values appear only for specific quadrant patterns?
    sub_to_quads = defaultdict(set)
    for (kind, qs), subs in by_quad.items():
        for s in subs:
            sub_to_quads[(kind, s)].add(qs)
    print("\n  Sub values used with exactly one quadrant pattern:")
    for (kind, s), qs_set in sorted(sub_to_quads.items()):
        if len(qs_set) == 1:
            print(f"    {kind:8s} sub=0x{s:02x}  ->  {next(iter(qs_set))}")
    print("\n  Sub values used with multiple quadrant patterns "
          "(may indicate sub is independent of quadrant):")
    for (kind, s), qs_set in sorted(sub_to_quads.items()):
        if len(qs_set) > 1:
            print(f"    {kind:8s} sub=0x{s:02x}  ->  "
                  f"{len(qs_set)} quadrants: {sorted(qs_set)[:5]}"
                  f"{'...' if len(qs_set) > 5 else ''}")


# ---------------------------------------------------------------- layer

def layer(rows):
    header("Sub vs overlap position (layer hypothesis)")

    # Group by tile so we can look at the position of each overlap.
    per_tile = defaultdict(list)   # (map, level, tile_index) -> [row, ...]
    for r in rows:
        if r["kind"] != "terrain":
            continue
        key = (r["map_path"], r["level"], r["tile_index"])
        per_tile[key].append(r)

    multi = {k: v for k, v in per_tile.items() if len(v) >= 2}
    print(f"  Tiles with >=2 terrain overlaps: {len(multi)} "
          f"(of {len(per_tile)} tiles with any overlap)")

    # For each position 0, 1, 2, 3, what sub values appear?
    pos_subs = defaultdict(Counter)
    for tile_rows in multi.values():
        for i, r in enumerate(tile_rows):
            pos_subs[i][r["sub"]] += 1
    for i in sorted(pos_subs):
        subs = pos_subs[i]
        print(f"\n  Position {i}: {sum(subs.values())} overlaps")
        for s in sorted(subs):
            print(f"    sub=0x{s:02x}  count={subs[s]}")

    # If sub were a layer index, position i would mostly see sub=i.
    print("\n  Fraction of overlaps where sub == position (layer hypothesis):")
    total = 0
    hits = 0
    for tile_rows in multi.values():
        for i, r in enumerate(tile_rows):
            total += 1
            if r["sub"] == i:
                hits += 1
    if total:
        print(f"    {hits}/{total} = {100*hits/total:.1f}%")


# ---------------------------------------------------------------- missing

def missing(rows, transitions_path):
    header("Masks present in dump vs transition file")

    t = core.TransitionFile(transitions_path)
    union = set()
    per_def = {}
    for name, d in t.definitions.items():
        s = {core.mcode_to_short(m) for m in d["mcode_order"]}
        per_def[name] = s
        union |= s

    in_dump = set(r["mask"] for r in rows)
    missing_from_defs = in_dump - union
    unused_in_dump = union - in_dump

    print(f"  Distinct masks in dump:  {len(in_dump)}")
    print(f"  Distinct masks in defs:  {len(union)}")
    print(f"  In dump but not in any definition: {len(missing_from_defs)}")
    if missing_from_defs:
        for m in sorted(missing_from_defs):
            print(f"    mask=0x{m:04x} mcode={core.short_to_mcode(m)}")
    print(f"  In definitions but not in dump: {len(unused_in_dump)}")
    if unused_in_dump:
        sample = sorted(unused_in_dump)[:40]
        print(f"    {[f'0x{m:04x}' for m in sample]}"
              f"{'...' if len(unused_in_dump) > 40 else ''}")

    # Are the definitions' sets identical to each other?
    print("\n  Are all definitions' mask sets identical?")
    names = sorted(per_def)
    if not names:
        return
    base = per_def[names[0]]
    diffs = {n: (per_def[n] - base, base - per_def[n]) for n in names[1:]}
    any_diff = any(a or b for a, b in diffs.values())
    if not any_diff:
        print(f"    YES ({len(base)} masks in every definition)")
    else:
        for n, (extra, lacking) in diffs.items():
            if extra or lacking:
                print(f"    {n}: +{len(extra)} extra, -{len(lacking)} missing")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="Path to h4dump.csv")
    ap.add_argument("--overview", action="store_true")
    ap.add_argument("--mask-sub", action="store_true")
    ap.add_argument("--mask-stability", action="store_true")
    ap.add_argument("--pairs", action="store_true")
    ap.add_argument("--pair-shapes", action="store_true")
    ap.add_argument("--road-vs-terrain", action="store_true")
    ap.add_argument("--quadrants", action="store_true")
    ap.add_argument("--layer", action="store_true")
    ap.add_argument("--missing", action="store_true")
    ap.add_argument("--transitions", help="Path to transitions JSON "
                                          "(required with --missing)")
    ap.add_argument("--all", action="store_true",
                    help="Run every analysis except --missing")
    args = ap.parse_args()

    rows = list(load_rows(args.csv))
    if not rows:
        print("No rows loaded; is the CSV empty?", file=sys.stderr)
        sys.exit(1)

    modes = {
        "overview": args.overview,
        "mask_sub": args.mask_sub,
        "mask_stability": args.mask_stability,
        "pairs": args.pairs,
        "pair_shapes": args.pair_shapes,
        "road_vs_terrain": args.road_vs_terrain,
        "quadrants": args.quadrants,
        "layer": args.layer,
        "missing": args.missing,
    }
    if args.all:
        for k in modes:
            modes[k] = (k != "missing")
    if not any(modes.values()):
        modes["overview"] = True

    if modes["overview"]:        overview(rows)
    if modes["mask_sub"]:        mask_sub(rows)
    if modes["mask_stability"]:        mask_stability(rows)
    if modes["pairs"]:           pairs(rows)
    if modes["pair_shapes"]:           pair_shapes(rows)
    if modes["road_vs_terrain"]: road_vs_terrain(rows)
    if modes["quadrants"]:       quadrants(rows)
    if modes["layer"]:           layer(rows)
    if modes["missing"]:
        if not args.transitions:
            print("--missing requires --transitions PATH", file=sys.stderr)
        else:
            missing(rows, args.transitions)


if __name__ == "__main__":
    main()