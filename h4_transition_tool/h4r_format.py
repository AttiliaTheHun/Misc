def detect_format(path):
    """Return 'heroes4' | 'v8' | 'gz' | 'unknown'"""
    with open(path, 'rb') as f:
        head = f.read(0x20)
    if head[0:5] != b"H4R\x05":
        return "unknown"
    # heroes4: bytes 0x08-0x09 == b"FD"
    if head[8:10] == b"FD":
        return "heroes4"
    # v8: bytes 0x04-0x08 are the little-endian u32 version, always 8
    if int.from_bytes(head[4:8], "little") == 8:
        return "v8"
    # gz: bytes 0x08-0x0A == b"\x1f\x8b\x08"
    if head[8:11] == b"\x1f\x8b\x08":
        return "gz"
    return "unknown"


def parse_heroes4(data):
    """Parse the heroes4.h4r format. Returns (header, entries, gap_table)."""
    data_offset = u32(data, 0x0C)
    num_files = u32(data, 0x10)
    gap_table = data[data_offset:data_offset + num_files]
    entries = []
    off = 0x14
    for i in range(num_files):
        entry, off = try_parse_entry(data, off)
        if entry is None:
            raise ValueError(f"failed to parse entry {i} at 0x{off:x}")
        entries.append(entry)
    return {
        "data_offset": data_offset,
        "num_files": num_files,
        "entries": entries,
        "gap_table": gap_table,
        "directory_end": off,
    }


def try_parse_entry(data, off):
    """Parse one entry, trying the simple variant then the path variant."""
    id_ = u32(data, off)
    ts = u32(data, off + 4)
    nlen = u16(data, off + 8)
    if nlen > 200 or off + 10 + nlen > len(data):
        return None, off
    name = data[off + 10:off + 10 + nlen].decode("ascii", errors="replace")

    # Try path variant: after name, we should see pathnamelen + path + padding
    pos = off + 10 + nlen
    if pos + 2 > len(data):
        return None, off
    pathlen = u16(data, pos)
    if 0 < pathlen < 500 and pos + 2 + pathlen + 2 + 12 <= len(data):
        # Check if the "type" field after path+padding is 0 or 3 (sane)
        type_ = u32(data, pos + 2 + pathlen + 2)
        if type_ in (0, 3):
            path = data[pos + 2:pos + 2 + pathlen].decode("ascii", errors="replace")
            offset = u32(data, pos + 2 + pathlen + 2 + 4)
            size = u32(data, pos + 2 + pathlen + 2 + 8)
            end = pos + 2 + pathlen + 2 + 12
            return {
                "id": id_, "timestamp": ts, "name": name, "path": path,
                "type": type_, "offset": offset, "size": size,
                "variant": "path", "entry_start": off, "entry_end": end,
            }, end

    # Simple variant: flags(u32) + type(u32) + offset + size
    if pos + 16 > len(data):
        return None, off
    flags = u32(data, pos)
    type_ = u32(data, pos + 4)
    if type_ not in (0, 3) or flags > 0x10000:
        return None, off
    offset = u32(data, pos + 8)
    size = u32(data, pos + 12)
    end = pos + 16
    return {
        "id": id_, "timestamp": ts, "name": name, "path": None,
        "flags": flags, "type": type_, "offset": offset, "size": size,
        "variant": "simple", "entry_start": off, "entry_end": end,
    }, end