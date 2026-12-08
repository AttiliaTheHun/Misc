"""
Parsers for Heroes of Might and Magic IV .h4c map files, transition .h4d
data (exported as JSON), and flat-folder terrain asset PNGs.

Stdlib only. Little-endian throughout.
"""

import os
import re
import struct
import zlib
import json


# =====================================================================
#  USER-EDITABLE: map game terrain names -> asset filename keys
# =====================================================================
#
# Asset filenames look like:  terrain.{KEY}.h4d.{N}.png
# where KEY is everything between "terrain." and ".h4d.", e.g.:
#
#     terrain.dirt.1.1.h4d.96.png        -> KEY = "dirt.1.1"
#     terrain.grass.1.h4d.42.png         -> KEY = "grass.1"
#     terrain.river.lava.1.h4d.07.png    -> KEY = "river.lava.1"
#
# The keys on the left are the *game's* terrain names, exactly as they
# appear in TERRAIN_NAMES below. Fill in entries as you discover them.
# Missing entries will fall back to a normalization + fuzzy match and,
# failing that, to colour-only rendering.
#
TERRAIN_ALIAS = {
    "water, shallow": "water.1.1", 
    "water, deep": "water.2.1",
    "grass, dry": "grass.1.1",    
    "grass, lush":"grass.2.1",
    "rough, rocky": "rough.1.1",   
    "rough, sun-baked": "rough.2.1",
    "swamp, deep": "swamp.1.1",   
    "swamp, shallow": "swamp.2.1",
    "volcanic, hot": "lava.1.1",  
    "volcanic, cool": "lava.2.1",
    "snow": "snow.1.1",           
    "ice": "snow.2.1",
    "sand, beach": "sand.1.1",    
    "sand, desert": "sand.2.1",
    "dirt": "dirt.1.1",           
    "dirt, mossy": "dirt.2.1",
    "subterranean, dirt": "subterranean.1.1", 
    "subterranean, rock": "subterranean.2.1",
    "water river": "river.water.1",    
    "lava river": "river.lava.1",
    "ice river": "river.ice.1",      
    "magic plains": "magic.all",
    "field of life": "magic.life",  
#    "enchanted stone":,
    "cursed ground": "magic.death.1",  
    "scorched earth": "magic.chaos.1",
    "magic garden": "magic.nature.1",   
    "field of glory": "magic.order",
}


# ---------------------------------------------------------------- terrain tables

TERRAIN_NAMES = {
    0x0000: "water, shallow", 0x0100: "water, deep",
    0x0001: "grass, dry",     0x0101: "grass, lush",
    0x0002: "rough, rocky",   0x0102: "rough, sun-baked",
    0x0003: "swamp, deep",    0x0103: "swamp, shallow",
    0x0004: "volcanic, hot",  0x0104: "volcanic, cool",
    0x0005: "snow",           0x0105: "ice",
    0x0006: "sand, beach",    0x0106: "sand, desert",
    0x0007: "dirt",           0x0107: "dirt, mossy",
    0x0008: "subterranean, dirt", 0x0108: "subterranean, rock",
    0x0009: "water river",    0x000a: "lava river",
    0x000b: "ice river",      0x000c: "magic plains",
    0x000d: "field of life",  0x000e: "enchanted stone",
    0x000f: "cursed ground",  0x0010: "scorched earth",
    0x0011: "magic garden",   0x0012: "field of glory",
}

TERRAIN_COLORS = {
    0x0000: "#5ba3d0", 0x0100: "#2e5b8e",
    0x0001: "#a8b878", 0x0101: "#5ea03e",
    0x0002: "#8a7a6a", 0x0102: "#c0a080",
    0x0003: "#3a4a2a", 0x0103: "#6a7a3a",
    0x0004: "#8b2a1a", 0x0104: "#6a3a2a",
    0x0005: "#e8e8f0", 0x0105: "#b0d8e8",
    0x0006: "#d4c08a", 0x0106: "#e8c860",
    0x0007: "#7a5a3a", 0x0107: "#5a6a3a",
    0x0008: "#4a3a2a", 0x0108: "#5a5a5a",
    0x0009: "#4a9ac8", 0x000a: "#e85a1a",
    0x000b: "#a8d8e8", 0x000c: "#8a6ac8",
    0x000d: "#50e050", 0x000e: "#9a8ab8",
    0x000f: "#4a2a5a", 0x0010: "#5a4a3a",
    0x0011: "#c86ac8", 0x0012: "#e8c840",
}

VALID_TERRAIN = set(range(0x0000, 0x0013)) | {
    0x0100, 0x0101, 0x0102, 0x0103, 0x0104,
    0x0105, 0x0106, 0x0107, 0x0108,
}
VALID_CAVE = {0x0000, 0x0001, 0x0101, 0x0002, 0x0102}

SIZE_TABLE = {0x4c: 76, 0x98: 152, 0xe4: 228, 0x0130: 304}
ELEVATION_PER_LEVEL = {76: 3117, 152: 12009, 228: 26677, 304: 47121}

ROAD_NAMES = {0: "none", 1: "stone", 2: "dirt", 3: "cobble"}
CAVE_STONE_NAMES = {
    0x0000: "none",       0x0001: "cave, no edge",
    0x0101: "cave, edge", 0x0002: "stone, no edge",
    0x0102: "stone, edge",
}


# ---------------------------------------------------------------- helpers

def mcode_to_short(mcode):
    """mCode (base-4 decimal digits) -> packed short. 212 -> 0x26."""
    v = 0
    for ch in str(int(mcode)):
        v = (v << 2) | int(ch)
    return v


def short_to_mcode(short):
    """Packed short -> mCode. 0x26 -> 212."""
    if short < 0:
        return None
    digits = []
    s = short
    while s:
        digits.append(s & 3)
        s >>= 2
    if not digits:
        digits = [0]
    return int("".join(str(d) for d in reversed(digits)))


def tile_rc(index, size):
    """
    Flat file index -> (row, col) in the diamond-frame coordinates.

    The valid map is the rectangle inscribed in the N x N diamond frame.
    Row r of the file has  count(r) = 2 * min(r, N+1-r)  cells, starting
    at  start(r) = N/2 - count(r)/2 + 1  (1-indexed column).

    First cell of the file (index 0) is (r=1, c=N/2), i.e. the top-right
    corner of the map rectangle; the top vertex of the *frame* (1,1) is
    not a valid cell.
    """
    if index < 0 or index >= _total_tiles(size):
        return None
    N = size
    remaining = index
    r = 1
    while True:
        count = 2 * min(r, N + 1 - r)
        if remaining < count:
            start = N // 2 - count // 2 + 1
            return r, start + remaining
        remaining -= count
        r += 1


def rc_to_index(row, col, size):
    """Inverse of tile_rc. Returns None if (row, col) is not a valid cell."""
    N = size
    if row < 1 or row > N:
        return None
    count = 2 * min(row, N + 1 - row)
    start = N // 2 - count // 2 + 1
    if col < start or col >= start + count:
        return None
    offset = 0
    for r in range(1, row):
        offset += 2 * min(r, N + 1 - r)
    return offset + (col - start)


def _total_tiles(size):
    N = size
    return sum(2 * min(r, N + 1 - r) for r in range(1, N + 1))


def tile_uv(row, col):
    """Diamond-frame (r, c) -> screen (u, v). u = c - r, v = c + r."""
    return col - row, col + row


def uv_to_rc(u, v):
    """Inverse of tile_uv."""
    if (u + v) % 2:
        return None
    col = (u + v) // 2
    row = (v - u) // 2
    return row, col


def normalize_terrain_name(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def parse_asset_filename(fn):
    """terrain.{KEY}.h4d.{N}.png -> (KEY, N) or None."""
    if not fn.startswith("terrain.") or not fn.lower().endswith(".png"):
        return None
    rest = fn[len("terrain."):-4]
    parts = rest.rsplit(".h4d.", 1)
    if len(parts) != 2:
        return None
    key, n = parts
    try:
        return key, int(n)
    except ValueError:
        return None


# ---------------------------------------------------------------- asset library

class AssetLibrary:
    """Flat folder of terrain PNGs named terrain.{KEY}.h4d.{N}.png."""

    def __init__(self, folder=None):
        self.folder = None
        self.keys = {}            # key -> {index: path}
        self._name_cache = {}
        if folder:
            self.load(folder)

    def load(self, folder):
        self.folder = folder
        self.keys = {}
        self._name_cache = {}
        if not os.path.isdir(folder):
            return
        for fn in sorted(os.listdir(folder)):
            p = parse_asset_filename(fn)
            if not p:
                continue
            key, n = p
            self.keys.setdefault(key, {})[n] = os.path.join(folder, fn)

    def lookup(self, semantic_name, variant=1):
        """Game terrain name -> asset key (or None)."""
        if semantic_name in self._name_cache:
            return self._name_cache[semantic_name]

        result = None

        # 1. Exact alias.
        alias = TERRAIN_ALIAS.get(semantic_name)
        if alias and alias in self.keys:
            result = alias

        # 2. Common normalizations.
        if result is None:
            norm = normalize_terrain_name(semantic_name)
            for cand in (norm, f"{norm}.{variant}", f"{norm}.1",
                         f"{norm}.1.1", f"{norm}.{variant}.1"):
                if cand in self.keys:
                    result = cand
                    break

        # 3. Conservative fuzzy: unique key starting with first token.
        if result is None:
            first = normalize_terrain_name(semantic_name).split("_")[0]
            if first:
                matches = [k for k in self.keys if k.startswith(first)]
                if len(matches) == 1:
                    result = matches[0]

        self._name_cache[semantic_name] = result
        return result

    def get(self, key, index):
        return self.keys.get(key, {}).get(index)

    def has(self, key, index):
        return index in self.keys.get(key, {})

    def summary(self):
        n_keys = len(self.keys)
        n_imgs = sum(len(v) for v in self.keys.values())
        lines = [f"Folder:  {self.folder}",
                 f"Keys:    {n_keys}",
                 f"Images:  {n_imgs}"]
        if n_keys:
            lines.append("Key list:")
            for k in sorted(self.keys):
                lines.append(f"  {k}: {len(self.keys[k])} images")
        return "\n".join(lines)


# ---------------------------------------------------------------- terrain offset finder

def _try_parse_tile(data, offset, dlen):
    if offset + 10 > dlen:
        return None
    terr = data[offset] | (data[offset + 1] << 8)
    if terr not in VALID_TERRAIN:
        return None
    if data[offset + 2] > 3:
        return None
    cave = data[offset + 3] | (data[offset + 4] << 8)
    if cave not in VALID_CAVE:
        return None
    if data[offset + 5] != 0 or data[offset + 6] != 0:
        return None
    if data[offset + 7] != 0x08 or data[offset + 8] != 0x00:
        return None
    n_terr = data[offset + 9]
    if n_terr > 4:
        return None
    offset += 10 + n_terr * 5
    if offset >= dlen:
        return None
    n_road = data[offset]
    if n_road > 4:
        return None
    offset += 1 + n_road * 4
    if offset > dlen:
        return None
    return offset


def _try_parse_all(data, start, num_tiles, num_levels):
    offset = start
    dlen = len(data)
    for _ in range(num_tiles * num_levels):
        offset = _try_parse_tile(data, offset, dlen)
        if offset is None:
            return None
    return offset


def find_terrain_start(data, num_tiles, num_levels, size):
    elevation_per_level = ELEVATION_PER_LEVEL.get(size)
    if elevation_per_level is None:
        return None
    expected_elevation = elevation_per_level * num_levels
    total_tiles = num_tiles * num_levels
    dlen = len(data)

    min_tile, max_tile = 11, 30
    low = max(20, dlen - expected_elevation - total_tiles * max_tile)
    high = dlen - expected_elevation - total_tiles * min_tile
    if low > high:
        return None

    most_likely = dlen - expected_elevation - total_tiles * 13
    most_likely = max(low, min(high, most_likely))
    max_delta = max(most_likely - low, high - most_likely)

    tol = 500
    fallback = None
    for delta in range(max_delta + 1):
        cands = (most_likely,) if delta == 0 else (most_likely - delta,
                                                    most_likely + delta)
        for cand in cands:
            if cand < low or cand > high:
                continue
            end = _try_parse_all(data, cand, num_tiles, num_levels)
            if end is None:
                continue
            remaining = dlen - end
            if abs(remaining - expected_elevation) <= tol:
                return cand
            if fallback is None:
                fallback = cand
    return fallback


# ---------------------------------------------------------------- .h4c container

class GzipBlob:
    def __init__(self, offset, length, payload):
        self.offset = offset
        self.length = length
        self.payload = payload
        self.map = None
        self.map_error = None
        try:
            self.map = H4Map(payload)
        except Exception as e:
            self.map_error = f"{type(e).__name__}: {e}"


class H4CFile:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.raw = f.read()
        self.path = path
        self.magic = self.raw[:10]
        self.is_campaign = self.magic == b"H4CAMPAIGN"
        self.blobs = self._find_gzip_blobs()

    def _find_gzip_blobs(self):
        blobs = []
        data = self.raw
        i, n = 0, len(data)
        while i < n - 2:
            if data[i:i + 3] == b"\x1f\x8b\x08":
                try:
                    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
                    out = d.decompress(data[i:])
                    out += d.flush()
                    consumed = len(data) - i - len(d.unused_data)
                    blobs.append(GzipBlob(i, consumed, out))
                    i += consumed
                    continue
                except zlib.error:
                    pass
            i += 1
        return blobs

    def summary(self):
        lines = [
            f"File:      {self.path}",
            f"Size:      {len(self.raw)} bytes",
            f"Magic:     {self.magic!r}",
            f"Type:      {'campaign' if self.is_campaign else 'single scenario'}",
            f"Map blobs: {len(self.blobs)}",
        ]
        for idx, b in enumerate(self.blobs):
            m = b.map
            if m:
                warn = f"  [{m.parse_warning}]" if m.parse_warning else ""
                lines.append(
                    f"  [{idx}] @0x{b.offset:06x} -> {len(b.payload)}B  "
                    f"grid={m.grid_size}  levels={m.num_levels}  "
                    f"tiles/level={m.num_tiles}  "
                    f"terrain@0x{m.terrain_start:06x}  "
                    f"elevation@0x{m.elevation_start:06x}{warn}")
            else:
                lines.append(
                    f"  [{idx}] @0x{b.offset:06x} -> {len(b.payload)}B  "
                    f"parse error: {b.map_error}")
        return "\n".join(lines)


# ---------------------------------------------------------------- map parser

class H4Map:
    MAGIC = b"\x1d\x00\x02\x00"

    def __init__(self, data, terrain_offset=None):
        self.data = data
        if data[:4] != self.MAGIC:
            raise ValueError(f"bad map magic: {data[:4].hex()}")
        self.size_code = struct.unpack_from("<H", data, 4)[0]
        if self.size_code not in SIZE_TABLE:
            raise ValueError(f"unknown size code 0x{self.size_code:04x}")
        self.grid_size = SIZE_TABLE[self.size_code]
        self.num_levels = data[6]
        self.header_unknown = data[7:11]
        self.num_tiles = (self.grid_size + 2) * (self.grid_size // 2)

        self.levels = []
        self.parse_errors = []
        self.parse_warning = None
        self.terrain_start = None
        self.elevation_start = None

        self._auto_or_given_offset(terrain_offset)

    def _auto_or_given_offset(self, terrain_offset):
        dlen = len(self.data)
        elevation_expected = ELEVATION_PER_LEVEL[self.grid_size] * self.num_levels

        if terrain_offset is None:
            offset = find_terrain_start(
                self.data, self.num_tiles, self.num_levels, self.grid_size)
            if offset is None:
                self.parse_warning = (
                    "auto-detect failed; using fallback offset 11, tile data "
                    "is probably wrong. Use map.parse_from(<offset>).")
                offset = 11
        else:
            offset = terrain_offset

        self._parse_from(offset, elevation_expected)

    def _parse_from(self, offset, elevation_expected):
        self.terrain_start = offset
        self.levels = []
        self.parse_errors = []
        cur = offset
        dlen = len(self.data)
        ok = True
        for lvl in range(self.num_levels):
            tiles = []
            for i in range(self.num_tiles):
                new = _try_parse_tile(self.data, cur, dlen)
                if new is None:
                    self.parse_errors.append(
                        (lvl, i, f"tile parse failed at 0x{cur:06x}"))
                    ok = False
                    break
                tiles.append(self._read_tile_at(cur, i))
                cur = new
            self.levels.append(tiles)
            if not ok:
                break
        self.terrain_end = cur if ok else None
        self.elevation_start = (cur if ok
                                else dlen - elevation_expected)
        self.elevation_bytes = dlen - self.elevation_start

    def parse_from(self, offset):
        elev = ELEVATION_PER_LEVEL[self.grid_size] * self.num_levels
        self.parse_warning = None
        self._parse_from(offset, elev)
        return self.terrain_start

    def _read_tile_at(self, start, index):
        d = self.data
        o = start
        terrain = d[o] | (d[o+1] << 8); o += 2
        road = d[o]; o += 1
        cave = d[o] | (d[o+1] << 8); o += 2
        unk1 = d[o] | (d[o+1] << 8); o += 2
        unk2 = d[o] | (d[o+1] << 8); o += 2
        n_terr = d[o]; o += 1
        terr_ints = []
        for _ in range(n_terr):
            tc = d[o] | (d[o+1] << 8)
            mc = d[o+2] | (d[o+3] << 8)
            sb = d[o+4]
            terr_ints.append((tc, mc, sb))
            o += 5
        n_road = d[o]; o += 1
        road_ints = []
        for _ in range(n_road):
            rc = d[o]
            mc = d[o+1] | (d[o+2] << 8)
            sb = d[o+3]
            road_ints.append((rc, mc, sb))
            o += 4
        return {
            "offset": start, "length": o - start, "index": index,
            "terrain": terrain, "road": road, "cave_stone": cave,
            "unk1": unk1, "unk2": unk2,
            "terrain_intersections": terr_ints,
            "road_intersections": road_ints,
        }

    def describe_tile(self, level, index):
        t = self.levels[level][index]
        row, col = tile_rc(index, self.grid_size)
        lines = [
            f"Tile {index} (level {level})  @0x{t['offset']:06x}  len={t['length']}",
            f"  Position:         row {row}, col {col}",
            f"  Base terrain:     0x{t['terrain']:04x}  "
            f"({TERRAIN_NAMES.get(t['terrain'], '?')})",
            f"  Road:             0x{t['road']:02x}  "
            f"({ROAD_NAMES.get(t['road'], '?')})",
            f"  Cave/stone:       0x{t['cave_stone']:04x}  "
            f"({CAVE_STONE_NAMES.get(t['cave_stone'], '?')})",
            f"  Unknown shorts:   0x{t['unk1']:04x}  0x{t['unk2']:04x}",
            f"  Terrain overlaps: {len(t['terrain_intersections'])}",
        ]
        for i, (tc, mc, sb) in enumerate(t["terrain_intersections"]):
            lines.append(
                f"    [{i}] terrain 0x{tc:04x} "
                f"({TERRAIN_NAMES.get(tc, '?')})  "
                f"mask 0x{mc:04x} (mCode {short_to_mcode(mc)})  sub=0x{sb:02x}")
        lines.append(f"  Road overlaps:    {len(t['road_intersections'])}")
        for i, (rc, mc, sb) in enumerate(t["road_intersections"]):
            lines.append(
                f"    [{i}] road 0x{rc:02x} ({ROAD_NAMES.get(rc, '?')})  "
                f"mask 0x{mc:04x} (mCode {short_to_mcode(mc)})  sub=0x{sb:02x}")
        return "\n".join(lines)


# ---------------------------------------------------------------- transition JSON

class TransitionFile:
    def __init__(self, path_or_dict):
        if isinstance(path_or_dict, dict):
            self.raw_json = path_or_dict
            self.path = "<in-memory>"
        else:
            with open(path_or_dict, "r", encoding="utf-8") as f:
                self.raw_json = json.load(f)
            self.path = path_or_dict
        self.definitions = {}
        for d in self.raw_json["mDefinitionList"]:
            name = "".join(chr(c) for c in d["mName"])
            self.definitions[name] = {
                "name": name,
                "mcode_order": [e["mCode"] for e in d["mEntryList"]],
                "entries": {e["mCode"]: e["mEntryDefinition"]
                            for e in d["mEntryList"]},
            }

    def names(self):
        return sorted(self.definitions.keys())

    def entries_by_mcode(self, name):
        return self.definitions[name]["entries"]

    def mask_bytes(self, name, mcode):
        e = self.entries_by_mcode(name).get(mcode)
        return None if e is None else bytes(v & 0xFF for v in e)

    def render_ascii(self, name, mcode, width_bytes=4, on="#", off="."):
        b = self.mask_bytes(name, mcode)
        if b is None:
            return f"<no entry for mCode {mcode} in {name}>"
        if len(b) % width_bytes:
            return f"<len {len(b)} % {width_bytes} != 0>  {b.hex()}"
        out = []
        for r in range(0, len(b), width_bytes):
            row = b[r:r + width_bytes]
            out.append("".join(
                on if (row[b_] >> bit) & 1 else off
                for b_ in range(width_bytes) for bit in range(8)))
        return "\n".join(out)

# ---------------------------------------------------------------- batch helpers

def iter_overlaps(map_obj, level=None):
    """
    Yield one dict per terrain or road overlap across all tiles of a map.

    Fields:
      map_path, level, tile_index, row, col, u, v
      kind ('terrain' | 'road')
      code, code_name
      mask, mcode, sub
      base_terrain, base_name, road_type, cave_stone
      n_terrain_overlaps, n_road_overlaps
    """
    levels = [level] if level is not None else range(len(map_obj.levels))
    N = map_obj.grid_size
    for lvl in levels:
        if not (0 <= lvl < len(map_obj.levels)):
            continue
        for t in map_obj.levels[lvl]:
            rc = tile_rc(t["index"], N)
            if rc is None:
                continue
            row, col = rc
            u, v = tile_uv(row, col)
            base = t["terrain"]
            base_name = TERRAIN_NAMES.get(base, "")
            for (tc, mc, sb) in t["terrain_intersections"]:
                yield {
                    "map_path": getattr(map_obj, "path", ""),
                    "level": lvl,
                    "tile_index": t["index"],
                    "row": row, "col": col, "u": u, "v": v,
                    "kind": "terrain",
                    "code": tc,
                    "code_name": TERRAIN_NAMES.get(tc, ""),
                    "mask": mc,
                    "mcode": short_to_mcode(mc),
                    "sub": sb,
                    "base_terrain": base,
                    "base_name": base_name,
                    "road_type": t["road"],
                    "cave_stone": t["cave_stone"],
                    "n_terrain_overlaps": len(t["terrain_intersections"]),
                    "n_road_overlaps": len(t["road_intersections"]),
                }
            for (rc_code, mc, sb) in t["road_intersections"]:
                yield {
                    "map_path": getattr(map_obj, "path", ""),
                    "level": lvl,
                    "tile_index": t["index"],
                    "row": row, "col": col, "u": u, "v": v,
                    "kind": "road",
                    "code": rc_code,
                    "code_name": ROAD_NAMES.get(rc_code, ""),
                    "mask": mc,
                    "mcode": short_to_mcode(mc),
                    "sub": sb,
                    "base_terrain": base,
                    "base_name": base_name,
                    "road_type": t["road"],
                    "cave_stone": t["cave_stone"],
                    "n_terrain_overlaps": len(t["terrain_intersections"]),
                    "n_road_overlaps": len(t["road_intersections"]),
                }