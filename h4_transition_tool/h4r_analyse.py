#!/usr/bin/env python3
"""
h4r_diagnose.py - Parse .h4r headers and directory, report on consistency.

Usage:
    python3 h4r_diagnose.py <folder_or_files>
    python3 h4r_diagnose.py /path/to/heroes4/data/

For each .h4r, prints:
  - header (magic, version, checksum/hash, FD marker, data_offset, num_files)
  - the first few entries (id, timestamp, name, flags, type, offset, size)
  - checks: num_files vs parsed entries vs (data_offset - 0x14) / entry_size
  - data section: first 32 bytes of first file, and last 32 bytes of archive
"""

import os
import struct
import sys


def u32(b, o): return struct.unpack_from("<I", b, o)[0]
def u16(b, o): return struct.unpack_from("<H", b, o)[0]


def parse_entries(archive, data_offset):
    """Parse directory entries from 0x14 until data_offset."""
    entries = []
    off = 0x14
    while off < data_offset:
        if off + 6 > data_offset:
            break
        file_id = u32(archive, off)
        timestamp = u32(archive, off + 4)
        namelen = u16(archive, off + 8)
        if namelen > 500 or off + 10 + namelen + 12 > data_offset:
            break
        name_bytes = archive[off + 10 : off + 10 + namelen]
        try:
            name = name_bytes.decode("ascii")
        except UnicodeDecodeError:
            name = "<non-ascii>"
        after_name = off + 10 + namelen
        flags = u32(archive, after_name)
        type_ = u32(archive, after_name + 4)
        file_offset = u32(archive, after_name + 8)
        file_size = u32(archive, after_name + 12)
        entry = {
            "id": file_id,
            "timestamp": timestamp,
            "name": name,
            "flags": flags,
            "type": type_,
            "offset": file_offset,
            "size": file_size,
            "dir_offset": off,
            "entry_size": after_name + 16 - off,
        }
        entries.append(entry)
        off = after_name + 16
    return entries, off


def diagnose(path):
    print("=" * 78)
    print(f"File: {path}")
    print(f"Size: {os.path.getsize(path):,} bytes")
    print("=" * 78)

    with open(path, "rb") as f:
        data = f.read()

    if len(data) < 0x14:
        print("  file too small for header")
        return

    magic = data[0:4]
    version = data[4]
    hash_or_checksum = u32(data, 4)  # same field as version+byte0, interesting
    fd_marker = data[8:10]
    reserved = u16(data, 10)
    data_offset = u32(data, 12)
    num_files_header = u32(data, 16)

    print(f"  Magic:            {magic!r}  version={version}")
    print(f"  Field @0x04:      0x{hash_or_checksum:08x}")
    print(f"  FD marker:        {fd_marker!r}")
    print(f"  Reserved:         0x{reserved:04x}")
    print(f"  data_offset:      {data_offset:,}")
    print(f"  num_files:        {num_files_header:,}")

    # Try to parse entries
    if data_offset > len(data) or data_offset < 0x14:
        print(f"  WARNING: data_offset out of range")
        return
    entries, parsed_end = parse_entries(data, data_offset)
    print(f"  Entries parsed:   {len(entries)}")
    print(f"  End of parsing:   0x{parsed_end:x} (data_offset=0x{data_offset:x}, "
          f"diff={data_offset - parsed_end})")

    if len(entries) != num_files_header:
        print(f"  *** MISMATCH: header says {num_files_header}, parsed {len(entries)}")

    # Sizes and offsets
    if entries:
        total_size = sum(e["size"] for e in entries)
        print(f"  Total file bytes: {total_size:,}")
        print(f"  Expected archive end: {entries[0]['offset'] + total_size:,} "
              f"(vs actual {len(data):,})")

        # Show first 5 entries
        print()
        print("  First 5 entries:")
        for e in entries[:5]:
            print(f"    [{e['dir_offset']:8x}] id={e['id']:08x} "
                  f"name={e['name']!r:40s} flags={e['flags']:x} type={e['type']} "
                  f"offset={e['offset']:x} size={e['size']}")

        # Show last entry
        print()
        print("  Last entry:")
        e = entries[-1]
        print(f"    [{e['dir_offset']:8x}] id={e['id']:08x} "
              f"name={e['name']!r:40s} flags={e['flags']:x} type={e['type']} "
              f"offset={e['offset']:x} size={e['size']}")

        # Distribution of flags and types
        flags_counts = {}
        for e in entries:
            flags_counts[e["flags"]] = flags_counts.get(e["flags"], 0) + 1
        print()
        print(f"  Flags distribution: {flags_counts}")

        types_counts = {}
        for e in entries:
            types_counts[e["type"]] = types_counts.get(e["type"], 0) + 1
        print(f"  Type  distribution: {dict(sorted(types_counts.items(), key=lambda x: -x[1])[:10])}")

        # Find the file that's actually at data_offset
        start_of_data = min(e["offset"] for e in entries)
        print()
        print(f"  First file offset: {start_of_data:,}")
        print(f"  Gap (header→data): {start_of_data - data_offset:,} bytes")
        if start_of_data > data_offset:
            gap = data[start_of_data:start_of_data + 32]
            print(f"  Gap bytes:  {gap.hex()}")

        # Peek at first file's magic
        e0 = entries[0]
        peek = data[e0["offset"] : e0["offset"] + 16]
        print()
        print(f"  First file '{e0['name']}' first 16 bytes: {peek.hex()}")

        # Peek at last file's magic
        eN = entries[-1]
        peekN = data[eN["offset"] : eN["offset"] + 16]
        print(f"  Last  file '{eN['name']}' first 16 bytes: {peekN.hex()}")

        # Check what's after last file
        end_of_last = eN["offset"] + eN["size"]
        if end_of_last < len(data):
            tail = data[end_of_last:end_of_last + 32]
            print()
            print(f"  Bytes after last file: {len(data) - end_of_last} "
                  f"(first 32: {tail.hex()})")

    # First 32 bytes of directory
    print()
    print(f"  Directory first 64 bytes: {data[0x14:0x14+64].hex()}")


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    if os.path.isdir(target):
        files = sorted(
            os.path.join(target, f)
            for f in os.listdir(target)
            if f.lower().endswith(".h4r")
        )
    else:
        files = [target]

    for path in files:
        try:
            diagnose(path)
            print()
        except Exception as ex:
            print(f"!! Error parsing {path}: {type(ex).__name__}: {ex}")
            print()


if __name__ == "__main__":
    main()