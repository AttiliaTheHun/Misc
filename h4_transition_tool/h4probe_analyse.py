#!/usr/bin/env python3
"""
h4probe_analyse.py - Analyze the results of h4probe.py

Usage:
    python3 h4probe_analyse.py valid_masks.txt
    python3 h4probe_analyse.py valid_masks.txt --dump dump.csv --transitions transitions.json
"""

import argparse
import csv
import sys
from collections import defaultdict

import h4core as core

# ---------------------------------------------------------------- loaders

def load_valid(path):
    """Read valid_masks.txt -> set of (mask, sub)."""
    valid = set()
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) == 2:
                try:
                    m = int(parts[0], 16)
                    s = int(parts[1], 16)
                    valid.add((m, s))
                except ValueError:
                    print(f"warn: skipping malformed line: {line!r}", file=sys.stderr)
    return valid


def load_dump_masks(path):
    """Read dump.csv -> set of masks seen in real maps."""
    masks = set()
    with open(path, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            try:
                masks.add(int(row["mask"]))
            except (ValueError, KeyError):
                pass
    return masks


def load_transitions(path):
    """Load transitions JSON -> set of packed-short masks, list of defs."""
    t = core.TransitionFile(path)
    masks = set()
    per_def = {}
    for name, d in t.definitions.items():
        s = {core.mcode_to_short(m) for m in d["mcode_order"]}
        per_def[name] = s
        masks |= s
    return masks, per_def


# ---------------------------------------------------------------- analysis

def analyse(valid, dump_masks, trans_masks, per_def):
    # ---- basic summary ----
    print("=" * 72)
    print("Basic summary")
    print("=" * 72)
    print(f"Valid (mask, sub) combinations: {len(valid)}")
    if valid:
        print(f"Valid masks:  {len({m for m, _ in valid})}")
        print(f"Valid subs:   {sorted({s for _, s in valid})}")
        print(f"Sub range:    0x{min(s for _, s in valid):02x} – "
              f"0x{max(s for _, s in valid):02x}")
        print(f"Mask range:   0x{min(m for m, _ in valid):04x} – "
              f"0x{max(m for m, _ in valid):04x}")

    # ---- sub distribution ----
    print()
    print("=" * 72)
    print("Sub distribution (how many valid masks per sub)")
    print("=" * 72)
    sub_count = defaultdict(int)
    for _, s in valid:
        sub_count[s] += 1
    for s in sorted(sub_count):
        bar = "#" * min(60, sub_count[s])
        print(f"  0x{s:02x}  {sub_count[s]:5d}  {bar}")

    # ---- per-mask sub range ----
    print()
    print("=" * 72)
    print("Per-mask sub range (first 30 masks sorted by mask)")
    print("=" * 72)
    per_mask = defaultdict(list)
    for m, s in valid:
        per_mask[m].append(s)
    masks_sorted = sorted(per_mask)
    for m in masks_sorted[:30]:
        subs = sorted(per_mask[m])
        contig = (subs[-1] - subs[0] + 1) == len(subs)
        print(f"  0x{m:04x}  subs=0x{subs[0]:02x}–0x{subs[-1]:02x}  "
              f"n={len(subs):2d}  {'contiguous' if contig else 'GAPS'}")
    if len(masks_sorted) > 30:
        print(f"  ... and {len(masks_sorted) - 30} more masks")

    # ---- comparison with dump and transitions ----
    valid_masks = {m for m, _ in valid}
    print()
    print("=" * 72)
    print("Comparison: valid-mask set vs dump vs transitions")
    print("=" * 72)
    if dump_masks is not None:
        print(f"  Valid-set masks:       {len(valid_masks)}")
        print(f"  Dump masks:            {len(dump_masks)}")
        print(f"  Transitions masks:     {len(trans_masks)}")
        print()
        print(f"  Valid ∩ dump:          {len(valid_masks & dump_masks)}")
        print(f"  Valid − dump:          {len(valid_masks - dump_masks)}"
              f"  (editor accepts, no map uses)")
        print(f"  Dump − valid:          {len(dump_masks - valid_masks)}"
              f"  (map uses, editor rejects!)")
        print(f"  Valid ∩ transitions:   {len(valid_masks & trans_masks)}")
        print(f"  Valid − transitions:   {len(valid_masks - trans_masks)}")
        print(f"  Transitions − valid:   {len(trans_masks - valid_masks)}"
              f"  (transitions has, editor rejects)")
        print(f"  Dump ∩ transitions:    {len(dump_masks & trans_masks)}")
        print()
        if valid_masks & dump_masks == valid_masks:
            print("  ★ Valid set is a SUBSET of dump masks.")
            print("    → The editor is stricter than real maps.")
        elif dump_masks & valid_masks == dump_masks:
            print("  ★ Dump masks are a SUBSET of the valid set.")
            print("    → Real maps use only masks the editor accepts.")
        else:
            print("  ★ Partial overlap: neither is a subset of the other.")
            print("    → There are masks the editor accepts that no map uses,")
            print("      AND masks real maps use that the editor rejects.")

        # list a few of each
        if valid_masks - dump_masks:
            print()
            print("  Editor-only masks (accepted but unused in dump):")
            sample = sorted(valid_masks - dump_masks)[:10]
            print(f"    {[f'0x{m:04x}' for m in sample]}"
                  f"{' ...' if len(valid_masks - dump_masks) > 10 else ''}")
        if dump_masks - valid_masks:
            print()
            print("  Dump-only masks (used in maps but editor rejects):")
            sample = sorted(dump_masks - valid_masks)[:10]
            print(f"    {[f'0x{m:04x}' for m in sample]}"
                  f"{' ...' if len(dump_masks - valid_masks) > 10 else ''}")

        # Are all dump masks valid for *some* sub, even if not all subs?
        dump_valid_subs = defaultdict(set)
        for m, s in valid:
            dump_valid_subs[m].add(s)
        dump_masks_seen_any_sub = {m for m in dump_masks if m in dump_valid_subs}
        print()
        print(f"  Dump masks with at least one valid sub: "
              f"{len(dump_masks_seen_any_sub)} / {len(dump_masks)}")

    # ---- per-definition coverage ----
    if per_def:
        print()
        print("=" * 72)
        print("Per-definition coverage in valid set")
        print("=" * 72)
        for name in sorted(per_def):
            masks = per_def[name]
            covered = masks & valid_masks
            print(f"  {name:20s} {len(covered):3d} / {len(masks):3d} masks valid")

    # ---- per-pair map of validity ----
    print()
    print("=" * 72)
    print("(mask, sub) coverage heatmap (only masks present in valid set)")
    print("=" * 72)
    print("  Each column is a sub value 0x00..0x1F; each row is a mask.")
    print("  '#' = valid combination in probe, '.' = invalid, ' ' = not probed")
    sub_cols = list(range(0x20))
    print("  mask   " + "".join(f"{s:x}" if s % 8 == 0 else " " for s in sub_cols))
    print("  " + "-" * (7 + len(sub_cols)))
    for m in masks_sorted:
        row = ""
        for s in sub_cols:
            if (m, s) in valid:
                row += "#"
            elif m in {mm for mm, ss in valid}:
                row += "."
            else:
                row += " "
        print(f"  0x{m:04x} {row}")

    # ---- mask × sub mask table (a bit more compact) ----
    print()
    print("=" * 72)
    print("Masks grouped by identical sub sets")
    print("=" * 72)
    groups = defaultdict(list)
    for m, s in per_mask.items():
        key = tuple(sorted(s))
        groups[key].append(m)
    for key, ms in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if len(ms) > 1:
            print(f"  {len(ms)} masks share subs {[f'0x{s:02x}' for s in key]}:")
            print(f"    {[f'0x{m:04x}' for m in sorted(ms)[:15]]}"
                  f"{' ...' if len(ms) > 15 else ''}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("valid_file", help="valid_masks.txt from h4probe.py")
    ap.add_argument("--dump", help="dump.csv (for cross-reference)")
    ap.add_argument("--transitions", help="transitions.json (for cross-reference)")
    args = ap.parse_args()

    valid = load_valid(args.valid_file)
    if not valid:
        print(f"No valid combinations loaded from {args.valid_file}", file=sys.stderr)
        sys.exit(1)

    dump_masks = load_dump_masks(args.dump) if args.dump else None
    if args.transitions:
        trans_masks, per_def = load_transitions(args.transitions)
    else:
        trans_masks, per_def = set(), {}

    analyse(valid, dump_masks, trans_masks, per_def)


if __name__ == "__main__":
    main()