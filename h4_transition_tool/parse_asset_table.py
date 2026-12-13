#!/usr/bin/env python3
"""
parse_asset_table.py - Parse the hex dump of the transition asset table.

Reads table.txt (xxd -A x -t x1z format), extracts the 4-byte entries, and
writes a JSON dict:
    {
      "base_terr_intr_terr": [[base_asset_0, intr_asset_0], [base_asset_1, ...], ...],
      ...
    }

Usage:
    python3 parse_asset_table.py table.txt asset_table.json
"""

import json
import re
import sys


def parse_hex_dump(path):
    """Read an xxd-style hex dump and return the raw bytes."""
    raw = bytearray()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            # xxd format: "00000000  02 0a a6 0e 02 0a 00 01  ...  |.....|"
            # Only take the bytes between the address and the ASCII column.
            m = re.match(r"^[0-9a-f]{8}\s+((?:[0-9a-f]{2}\s+){1,16})", line)
            if not m:
                continue
            hex_part = m.group(1).strip()
            for tok in hex_part.split():
                raw.append(int(tok, 16))
    return bytes(raw)


def parse_entries(raw):
    """
    Parse 4-byte entries into a dict.
    Entry layout: [base_terr, base_asset, intr_terr, intr_asset]

    Group by (base_terr, intr_terr) and accumulate the list of
    (base_asset, intr_asset) pairs. The list index is the sub.
    """
    table = {}
    # Skip the first 7 zero bytes (unconfirmed header / padding)
    # Actually, let's just scan for non-zero patterns, keeping 4-byte alignment.
    for i in range(0, len(raw) - 3, 4):
        b0, b1, b2, b3 = raw[i], raw[i+1], raw[i+2], raw[i+3]
        if b0 == 0 and b1 == 0 and b2 == 0 and b3 == 0:
            continue
        # Validate: terrains should be 0x00..0x12
        if b0 > 0x12 or b2 > 0x12:
            # Not a valid entry, skip
            continue
        key = (b0, b2)
        if key not in table:
            table[key] = []
        table[key].append((b1, b3))
    return table


def main():
    if len(sys.argv) < 3:
        print("Usage: python3 parse_asset_table.py table.txt asset_table.json")
        sys.exit(1)
    raw = parse_hex_dump(sys.argv[1])
    table = parse_entries(raw)

    # Convert to JSON-friendly string keys
    out = {}
    for (bt, it), pairs in table.items():
        out[f"{bt:02x}_{it:02x}"] = pairs

    with open(sys.argv[2], "w") as f:
        json.dump(out, f, indent=1)
    print(f"Wrote {sys.argv[2]}: {len(out)} terrain pairs, "
          f"{sum(len(v) for v in out.values())} total entries")


if __name__ == "__main__":
    main()