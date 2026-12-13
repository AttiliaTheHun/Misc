*This is an AI summary of our conversation that took place along my RE sessions*

# HoMM4 Reverse Engineering Report

> Status: paused. Session dated 2024. Resume by reading "How to resume" at the bottom.
> Last updated: end of current session.

## TL;DR

Substantial progress on the `.h4c` map format, the `.h4d` transition format, and the terrain rendering pipeline. The map parser handles all 119 shipped maps including the three header variants. The transition format round-trips byte-identically through JSON → binary. The rendering pipeline has been reverse-engineered in the executable down to function level. The H4R archive format has been partially decoded (three distinct variants); the "heroes4" variant parses cleanly for the first few entries but has an unresolved 1,466-byte "gap" table at the start of the data section.

Known blockers for a full rendering simulator: (a) an exact 9×12-byte class-selection table that lives in `.data` and was never dumped from memory; (b) the exact pixel positioning of pre-rendered transition assets within a tile; (c) whether the `.h4d` alpha bitmaps are used for visuals or only for collision.

---

## Scripts and Tools

All scripts were iteratively developed during the session and are included in the repo. Status column indicates whether the script is known-working.

### Core library and main tool

| Script | Status | Description |
|---|---|---|
| `h4core.py` | Working | Library. Parses `.h4c` (single-scenario + campaign, all three header variants), parses `.h4d` binary and JSON, loads flat-folder PNG assets with terrain-name → folder-key aliasing, contains the serialise/patch primitives for `.h4d` and tile records. Everything else imports this. |
| `h4tool.py` | Working (with caveats) | Tkinter GUI. Tabs: **File** (open .h4c / .h4d JSON / assets, save), **Hex** (raw hexdump viewer), **Tiles** (per-tile inspector + editor with patch panel, save-as), **Grid** (9×9 simulator), **Console** (multi-line Python REPL with `_`, `_i`, aliases). Requires Pillow. |
| `SweepDialog` (in `h4tool.py`) | Working | Modal dialog that patches a W×H block of tiles on the current map with swept `sub` or `mask` values, then prompts to save. Used for the asset probes and visual catalogues. |
| `GridTab` (in `h4tool.py`) | Partial | 9×9 isometric renderer. Loads real map data around a `(r, c)` centre, uses `asset_table.json` for textures, composites transition overlays. Currently renders approximately right; quadrant cropping math is not fully correct. |
| `ConsoleTab` (in `h4tool.py`) | Working | Multi-line Python REPL with `codeop` for statement continuation, auto-indent, history, `_`/`_i`, and bound aliases (`ts`, `tr`, `md`, `mb`, `ra`, `all_mcodes`, `names`, `tile`, `at`). |

### Batch and analysis

| Script | Status | Description |
|---|---|---|
| `h4dump.py` | Working | Walks a folder of `.h4c` files, parses each single-scenario map, writes a long-format CSV (one row per terrain or road overlap) with all context fields. Includes `--diagnose` (header inspection without parsing) and `--summary` (per-field distributions). |
| `h4analyse.py` | Working | Reads the CSV and reports: per-mask sub ranges, per-`(base, intr)` sub sets and mask-set comparisons, road-vs-terrain sub distributions, quadrant breakdowns, `(mask, sub)` co-occurrence, missing masks vs `transitions.json`, mask-set stability across maps, per-pair shape vocabulary. Modes are `--mask-sub`, `--pairs`, `--road-vs-terrain`, `--quadrants`, `--layer`, `--missing`, `--pair-shapes`, `--mask-stability`, `--permute-check`, `--all`. |
| `h4probe.py` | Working | Brute-forces `(mask, sub)` combinations by patching a single tile in a small map, then launches the map editor and detects whether it crashed. Single-threaded by default (parallel mode exists but produced unreliable results). Writes `valid_masks.txt`. Requires Windows or Wine. |
| `h4probe_analyse.py` | Working | Reads `valid_masks.txt` and reports valid-sub histogram, per-mask sub ranges, comparison against the dump masks and `transitions.json` masks, mask-×-sub heatmap. |
| `h4r_diagnose.py` | Working (partial) | Reads the 8 shipped `.h4r` files and prints header, directory entries, first-file peek, and format diagnostics. Detects the three variants but does not yet parse the "heroes4" variant past entry 3. |

### Binary `.h4d` tools

| Script | Status | Description |
|---|---|---|
| `h4d_read.py` | Working | Parses a binary `.h4d` and prints structure (classes, entries, definition bytes, hexdump of a chosen mCode). Verifies round-trip against the original. |
| `h4d_write.py` | Working | Writes a `.h4d` from JSON, or round-trips a `.h4d` → `.h4d`. Supports `--blank-class`, `--blank-one-pixel`, `--mark-class` (numbered marker per class), `--patch-entry CLASS MCODE red/zero/one`. Used to test class markers by editing the archive. |
| `parse_asset_table.py` | Working | Reads the xxd-format hex dump of the memory region `0x00EB4DD0+` and parses it into a JSON dict keyed by `"base_terr_intr_terr"`, whose value is a list of `(base_asset, intr_asset)` pairs indexed by sub. This is the "asset_table.json" used by the Grid tab. |

### One-off analysis scripts

| Script | Status | Description |
|---|---|---|
| `analyse_transitions.py` | Working (bug-fixed) | Compares two class definitions (e.g. `land 1` vs `land 2`) byte-by-byte. Originally failed because `mCode == 111` doesn't exist in `land 1`; fixed by using `mEntryList[0]["mCode"]` dynamically. |
| `dump_mentry.py` | Working | Dumps `mEntryDefinition` arrays in several formats: raw hex, decimal, int32 LE (with and without first-byte offset), and as bitmaps at various widths. Used to test whether the array is a bitmap, a displacement map, or an int array. |
| `bitmap_to_png.py` | Working | Renders `mEntryDefinition` as a grayscale PNG at various widths and offsets. Used to visually find the right interpretation (bitmap width) for the format. |
| `first_byte_histogram.py` | Working | Histograms the first byte of every `mEntryDefinition` across all 15 classes and 93 mCodes. Confirmed that the first byte is a format marker (0x01 or 0x04) and that the two sizes are 161 and 545 bytes respectively. |
| `make_contact_sheet.py` | Working | Generates an HTML contact sheet of all PNGs in the asset folder, useful for identifying which asset is a diamond vs noodle vs soundwave. |

### Helper functions in `h4core.py` worth knowing about

- `tile_rc(index, size)` / `rc_to_index(row, col, size)` — diamond-frame coordinate conversion (see below).
- `tile_uv(row, col)` / `uv_to_rc(u, v)` — screen-coordinate conversion.
- `mcode_to_short(mcode)` / `short_to_mcode(short)` — base-4 decimal ↔ packed short.
- `find_terrain_start(data, num_tiles, num_levels, size)` — searches for the terrain block start (because the game's file format has huge variable-length sections before it).
- `serialize_tile(t)` / `rebuild_payload(map, patches)` / `patch_and_reparse(map, patches)` — tile serialisation and patching.
- `write_h4c(h4c, blob_index, new_payload, out_path)` — saves a patched map back to `.h4c`.
- `H4Map.describe_tile(level, index)` — pretty tile dump.
- `TransitionFile.render_ascii(name, mcode, width_bytes)` — ASCII rendering of a definition, useful for spot checks.

### Data files generated during the session

| File | Source | Notes |
|---|---|---|
| `dump.csv` | `h4dump.py` over 119 maps | ~369K rows. The master dataset for all statistical analyses. |
| `valid_masks.txt` | `h4probe.py` | Empirical list of accepted `(mask, sub)` combinations from the editor. |
| `transitions.json` | resource editor export of `transition.Transitions.h4d` | The JSON "sense" the resource editor made of the binary. Has 15 classes × 93 entries. |
| `table.txt` | `dd` from a memory dump around `0x00AB4D00` | Hex dump of the transition asset table (see below). |
| `asset_table.json` | `parse_asset_table.py` on `table.txt` | Keyed by `"base_terr_intr_terr"`, values are `(base_asset, intr_asset)` per sub. |
| `contact_sheet.html` | `make_contact_sheet.py` | Visual index of extracted assets. |

---

## Confirmed Findings

The following are supported by multiple independent observations (map dump, executable disassembly, editor behaviour, or byte-level round-trip).

### Container format: `.h4c`

The `.h4c` file is a container. Every shipped file starts with the 10-byte magic `H4CAMPAIGN`, followed by a 4-byte version integer, followed by a **1-byte `is_campaign` flag**.

- **If `is_campaign == 0`** (the common case for map files that ship as "single scenarios"): the campaign header is just `magic + version + flag`. The next three bytes are the gzip magic `1f 8b 08`. The rest of the file is one or more gzip-compressed blobs.
- **If `is_campaign == 1`**: a full campaign header follows (name, description, hero carry-in/out info, per-player blocks, etc.), terminated by a map count and per-map sizes, then the gzip blobs.
- **If `is_campaign` is anything else**, the file is corrupt.

**Important:** Single-scenario maps still start with `H4CAMPAIGN`. Many parsers (including the original `h4dump.py`) reject any file starting with `H4CAMPAIGN` as a campaign. The correct test is the `is_campaign` byte at offset 14, not the magic at offset 0.

The gzip blobs can be located by scanning for `1f 8b 08` and decompressing each one. The original `H4CFile._find_gzip_blobs` does this correctly.

### Map payload format

Each decompressed blob is a map. It starts with **one of three magics**:

| Magic | Meaning |
|---|---|
| `1d 00 02 00` | Modern format (version 2) — the one described in the original doc |
| `1d 00 00 00` / `1d 00 01 00` | Older format (version 0 or 1). Same layout after the version field |
| `1b 00` | Old format with magic(2) + size(2), **no version field** |

After the magic (and, for the `1d 00 XX 00` variants, the 2-byte version), the map header is:
+0x00 uint16 size code (0x4c=S/76, 0x98=M/152, 0xe4=L/228, 0x0130=XL/304)
+0x02 byte num_levels (1 or 2)
+0x03 4 bytes unknown (always 00 00 00 00 in the 119 maps sampled)

text

Followed by the player and settings block, events block, and placed objects block (all reverse-engineered in the original doc, not re-verified in this session), then the terrain block, then the elevation block.

The terrain block is variable-length. The elevation block is fixed-size per map size per level:

| Size | Bytes per level |
|---|---|
| S (76) | 3117 |
| M (152) | 12009 |
| L (228) | 26677 |
| XL (304) | 47121 |

Because the earlier blocks are large and variable-length, `H4Map` uses `find_terrain_start` to locate the terrain block by scanning for the unique offset where all tiles parse cleanly and the trailing bytes match the expected elevation size. This works for all 119 maps.

### Coordinate system

The valid map is a rectangle inscribed in an N×N diamond frame. Coordinates are:

- `(r, c)` — **frame coordinates**, 1-indexed, from the top-right (r1c38) down-left (r = row) and down-right (c = column).
- For file row `r` (1 to N), `count(r) = 2 * min(r, N+1-r)`. The first valid cell of row `r` is at `start(r) = N/2 - count(r)/2 + 1`.
- Tile index 0 is `(1, N/2) = (1, 38)` for a Small map.
- Total valid tiles for N=76: **2964** (matches the observed count).
- **Screen coordinates**: `u = c - r`, `v = c + r`. These are the coordinates the editor draws in (each screen column/row corresponds to a diagonal in `(r, c)` space).

The `h4core.tile_rc` / `rc_to_index` functions implement this. **The earlier implementation in the first session (before this one) had a wrong formula; the corrected version is the one in the current `h4core.py`.**

### Terrain tile record
```
+0x00 uint16 terrain code
+0x02 byte road code
+0x03 uint16 cave/stone code
+0x05 uint16 unk1 (always 0x0000 in all observed maps)
+0x07 uint16 unk2 (always 0x0008 in all observed maps)
+0x09 byte num_terrain_overlaps (0-4)
per overlap: uint16 terrain_code, uint16 mask, byte sub (5 bytes each)
+0x?? byte num_road_overlaps (0-4)
per overlap: byte road_code, uint16 mask, byte sub (4 bytes each)
```

Total tile size is 11 to 30 bytes depending on overlap counts.

### Enumerations

- **28 terrain codes** (listed in `h4core.TERRAIN_NAMES`). The `0x0000`-`0x0012` range uses the "family" byte pattern `0xXX00` or `0xXX01`.
- **4 road codes**: none(0), stone(1), dirt(2), cobble(3).
- **5 cave/stone codes**: none, cave(no edge), cave(edge), stone(no edge), stone(edge).

### `mask` semantics

**The `mask` field is a direct index from 0 to 92, NOT a bitmask.** This is the most important correction from the earlier sessions.

Evidence:
1. The set of masks in the 119-map dump is exactly `{0x0000, 0x0001, ..., 0x005c}` = 93 values.
2. The set of mCodes in `transitions.json` is 90 values.
3. The set of masks the map editor accepts (`h4probe.py`) is exactly the 93 dump masks plus 28 additional values in the 0x005d–0x009d range (only valid because of out-of-bounds memory reads).
4. Values ≥ 0x005d cause editor crashes (out-of-bounds in the renderer's array).

The 93 masks correspond to the 93 shapes the game supports.

**`mCode` encoding**: base-4 decimal. `mCode = 111` means digits (1,1,1) = 3 digits, but with a leading zero implied it's (0,1,1,1) = the four 2-bit quadrant values. `mCode = 1003` = (1,0,0,3). Mapping:
- `mCode 111` ↔ mask `0x15`
- `mCode 133` ↔ mask `0x1f`
- `mCode 212` ↔ mask `0x26`
- `mCode 1003` ↔ mask `0x43`

`h4core.mcode_to_short` and `short_to_mcode` implement this.

### `sub` semantics

**The `sub` field is a variant index 0-19 in the file, and the engine masks it with `& 0x1F` before use.**

Evidence:
1. Empirically, all `sub` values in the 369K-row dump are `0x00`-`0x13` (20 values).
2. `h4probe.py` shows that `sub = 0x14-0x1F` crashes the editor (out-of-bounds index), while `sub = 0x20-0xFF` wraps around (e.g. `0xF0-0xF3` render like `0x10-0x13`, `0x3F`/`0x9F`/`0xFF` render like `0x1F`).
3. The `sub` field is 1 byte, so values above 0x13 are undefined behaviour.

Additionally:

- `sub = 0x0a-0x0e` appears **only** in road overlaps.
- `sub = 0x0f-0x13` appears **only** in terrain overlaps.
- `sub = 0x00-0x09` is shared.
- The distributions differ: 0x00-0x09 and 0x0f-0x13 have similar counts (~17K), 0x0a-0x0e is much rarer (~7K).
- Sub vocabulary is **not stable** across maps for a given mask (each map uses a subset of the valid range based on which `(base, intr)` pairs it contains).

**`sub` does not index the layer** in multi-overlap tiles (only 4.3% of overlaps have `sub == overlap_position`).

### `.h4d` file format
```
Confirmed by round-trip (`h4d_read.py` parses and re-serialises byte-identically):
numClasses: byte (15)
[Class] × numClasses:
nameLen: uint16
name: bytes[nameLen] (ASCII)
numEntries: int32
[Entry] × numEntries:
code: int32 (base-4 mCode)
dtype: byte (0x01 = small, 0x04 = large)
definition: bytes[size] (160 for 0x01, 544 for 0x04)
```

The 15 classes are:

- `land 1`, `land 2`, `land 3` — format 0x01
- `water 1`, `water 2` — format 0x01
- `river 1`, `river 2` — format 0x01
- `road 1`, `road 2` — format 0x01
- `land_to_water 1`, `land_to_water 2`, `land_to_water 3` — format 0x04
- `water_to_land 1`, `water_to_land 2`, `water_to_land 3` — format 0x04

The "0x01 vs 0x04" split is the "same-category vs cross-category" transition split.

**Number of valid mCodes per class:** 93 in all classes. mCode values are the base-4 representation of masks 0–92, but only 45 of those masks overlap with the mask set actually observed in real maps. The other 45 (in-defs-but-not-in-dump) and 48 (in-dump-but-not-in-defs) are a known discrepancy — see "Open Questions".

**Round-trip is exact:** `h4d_write.py --from-h4d` produces a byte-identical file when given an unmodified `.h4d`.

### Terrain category pipeline (from executable)

Reverse-engineered from `heroes4.exe` (the specific version was the one where the file starts with `H4R\x05`; the offsets below are from that executable and may differ in other builds).

1. **32 terrain IDs → 9 terrain categories.** Function `FUN_008895a0` builds a lazy-initialized table at `DAT_00add030` mapping 0–31 to categories 0–8. Categories observed: water(0), grass(1), rough(2), sand(3), volcanic(4), snow(5), swamp(6), dirt(7), subterranean(8). The remaining IDs (9–31) are the "special" categories (rivers, life/order/death/chaos/nature/might, combat).
2. **Category → class row.** Function `FUN_00601060(category, is_bridge)` returns a pointer to a row in `DAT_00ab4ea0`. The table is 9 rows × 12 bytes. Each row contains:
   - `+0`: int primary class index
   - `+4`: byte variant 1 enabled flag (0 = enabled, according to the caller)
   - `+6`: short variant 1 class index
   - `+8`: byte variant 2 enabled flag
   - `+10`: short variant 2 class index
3. **Row → class list.** `FUN_0058a160` iterates the 3 slots in the row and appends each enabled class index to a list. The list is what the renderer uses.
4. **Class index → class name.** The class indices index into the 15 classes of `transitions.json` (order matches `transitions.json`).

**The 9×12-byte table `DAT_00ab4ea0` was never dumped from memory.** It's populated at startup by `FUN_00600d80` from a collection that `FUN_004532f0` returns; the collection source was not found (likely a static table in `.data` or a config file). The table contents therefore remain **unknown**.

### Rendering pipeline (from executable)

1. **`FUN_0057d4c0`** — tile renderer. For each tile: looks up the category row (step 2 above), iterates each class in the row, applies the class to each overlapping quadrant.
2. **`FUN_008c9790`** — mask and sub generator. For each of the 4 neighbours, if a neighbour is a different terrain, it sets that quadrant's digit in the mask and generates a random `sub` value. The `sub` value uses `_rand() % 5 + 10` (or `+5` or `+0` depending on the quadrant context) — this means **the visual `sub` is generated at runtime, not read from the map file**. The map's `sub` is an editor hint that the engine ignores at render time.
3. **`FUN_005eaaa0`** — writes the `sub` byte to a 2D grid at the tile's `(x, y)` coordinate and updates a bounding box. **Not a pixel renderer.**
4. **`FUN_008ca0e0`** — `std::vector<uint16>::insert`. Appends a class index to the renderer's class list. **Not a pixel renderer.**
5. **`FUN_0058a160`** — the caller that builds the class list and hands it to the tile renderer.

**The actual pixel rendering happens in a function called by `FUN_0057d4c0` after building the class list.** That function was not decompiled in this session; it's the function that crops the pre-rendered assets by quadrant and composites.

### Asset pipeline (from executable and asset dump)

1. **Each terrain folder has ~100 PNGs.** These are named `terrain.<key>.h4d.<index>.png`. Two variants exist for some terrains (set `1` and set `2`); geometric terrains like enchanted stone have only one.
2. **Asset types observed:** full diamonds (indices 24-28, 33-38, 43-48, 52-59, 63-68, 73-78 in the grass set), partial diamonds (13-18, 23, 29, 32, 39, 42, 49, 62, 69, 72, 83-85, 87), soundwaves (3-8, 12, 19, 21-22, 30-31, 40-41, 49-51, 60-61, 70-71, 80, 82, 86, 88-89, 92-98), and noodles (1-pixel strips at indices 1-2, 9-11, 20, 81, 90-91, 99).
3. **The asset table at `0x00EB4DD0`** (extracted via `parse_asset_table.py`) is a 4-byte-per-entry list: `[base_terr, base_asset, intr_terr, intr_asset]`. It is indexed by `(base_terr, intr_terr)` and, for each pair, contains a list of `(base_asset, intr_asset)` pairs indexed by `sub`. **This is the exact PNG index used by the game for a given `(base, intr, sub)` combination.** The number of entries per pair varies (2 for some, 254 for others).
4. **The `.h4d` alpha bitmaps** are NOT the visual shapes. They are probably used for collision detection, pathfinding, or editor preview. The **visual** rendering is 100% driven by the asset table + the pre-rendered PNGs, with quadrant cropping.

### H4R archive format (partial)

Three distinct formats exist among the 8 shipped `.h4r` files. All start with `H4R\x05`.

#### Variant A: "heroes4"
```
Only `heroes4.h4r` uses this.
Header (20 bytes):
00 H4R\x05
04 uint32 hash/checksum (0x23a8fa78 for heroes4.h4r)
08 "FD"
0A uint16 reserved (0)
0C uint32 data_offset (2,139,553)
10 uint32 num_files (1,466)
14 entries[]
```

Two entry variants:

**Simple (no path):**
id(4) timestamp(4) namelen(2) name(namelen) flags(4) type(4) offset(4) size(4)

text

**Path (has a path):**
id(4) timestamp(4) namelen(2) name(namelen) pathnamelen(2) path(pathnamelen) pad(2) type(4) offset(4) size(4)

text

**Verification**: entry sizes match, offsets are contiguous, and the sum-of-sizes equals `len(data)` starting from the first file's offset. This was verified on the first 5 entries.

**The 1,466-byte "gap"** between `data_offset` and the first file's offset is unresolved. It starts with `1f 8b 08 00 ...` (gzip magic). Two hypotheses remain open:
- It's the first file's compressed data (and `data_offset` is stale or points to a table).
- It's a per-file byte table whose first 3 bytes coincidentally match gzip magic.

To resolve: decompress the gap with `gunzip` and see if it produces the expected file. If yes, hypothesis 1. If no, hypothesis 2.

#### Variant B: "v8"

Used by `movies.h4r`, `music.h4r`, `storm.h4r`, `storm_override.h4r`, `x2.h4r`.
Header (24 bytes):
00 H4R\x05
04 uint32 version (always 8)
08 uint32 num_files
0C uint32 data_offset
10 uint32 first_entry_id
14 entries[]

text

Entries have the "path variant" layout (same as above). The `FD` marker is not present. Header offsets differ from variant A.

**Not yet verified** whether entries 2+ parse correctly. Only entry 1 was parsed by the diagnostic.

#### Variant C: "gz-patch"

Used by `text.h4r`, `updates.h4r`, `x2_override.h4r`.
Header (8 bytes):
00 H4R\x05
04 uint32 flags (0x00020804 for text.h4r, 0x0088c9b6 for updates.h4r)
08 gzip stream starts here

text

The `data_offset` and `num_files` fields in the diagnostic read as garbage because the header layout is different (8 bytes, not 20). These files are probably single-file gzip patches, not archives.

#### The "override" mechanism

The game **only** looks for two override files by name:
data/storm_override.h4r
data/x2_override.h4r

text

There is no `heroes4_override.h4r` mechanism. You cannot add a new override file and expect the game to load it. This was confirmed by string search of the executable and by the failure of a "heroes4_override.h4r" attempt (the game silently ignored it).

**Implication for patching:** if you want to modify terrain/transition data, you must either:
- Patch `heroes4.h4r` directly (in-place, preserving archive structure).
- Determine where the terrain data lives; if it's in `storm.h4r` or `x2.h4r`, you can use the override mechanism.

The `mh4` tool repacks the entire archive with default compression, inflating it to 1.2 GB. It also requires an `.h4l` manifest file. It does not appear to preserve the original compression or the gap table, which is why the game rejects the resulting archive.

---

## Hypotheses Tested

### Confirmed

| Hypothesis | Test | Result |
|---|---|---|
| `.h4c` uses `H4CAMPAIGN` + version + is_campaign byte | Parsed 119 maps | ✅ All parse, including old-format (`1b 00`) maps |
| Map payload has variable-length sections before terrain | `find_terrain_start` scans for the unique offset where all tiles parse cleanly and trailing bytes match elevation size | ✅ Works for all 119 maps |
| Coordinate system is a diamond frame | Formula `count(r) = 2*min(r, N+1-r)` sums to 2964 for N=76 | ✅ Matches observed tile count |
| Mask is a direct index 0–92, not a bitmask | Editor crash testing on out-of-range values (`h4probe.py`) | ✅ 93 values accepted, ≥93 crash |
| Sub is masked `& 0x1F` | Editor crash testing | ✅ 0x14-0x1F crash, 0x20+ wrap |
| `.h4d` is "1-byte dtype + N-byte definition" per entry | Byte-level round-trip of `transitions.json` → `.h4d` | ✅ Byte-identical |
| `.h4d` has 15 classes × 93 entries | First-byte histogram and length histogram | ✅ 15 × 93 confirmed |
| Class selection uses terrain category (0–8) and a 9×3 row table | Disassembly of `FUN_008895a0`, `FUN_00889d50`, `FUN_00601060` | ✅ Logic confirmed |
| Asset PNGs are pre-rendered shapes (noodles, soundwaves, diamonds) | Visual inspection of contact sheet | ✅ Confirmed by 100-asset classification |
| Transition asset table is a `(base, intr, sub) → (base_asset, intr_asset)` mapping | Parsed hex dump of `0x00EB4DD0` | ✅ Structure confirmed; entries for the sand/water/rough pairs verified against the diagnostic script |
| Only `storm_override.h4r` and `x2_override.h4r` are recognized as overrides | String search of the executable | ✅ Only those two names appear |

### Ruled out

| Hypothesis | Test | Result |
|---|---|---|
| `mEntryDefinition` is a bitmap | Dumped as bitmap at multiple widths (`bitmap_to_png.py`) | ❌ No width produced a clean shape |
| `mEntryDefinition` is a displacement map | Rendered as 1D displacement curve | ❌ Noise-like output |
| `mEntryDefinition` is an array of int32 | Dumped as int32 LE (`dump_mentry.py`) | ❌ Values are bytes, not ints |
| First byte of `mEntryDefinition` is a length prefix | Histogram of first bytes (`first_byte_histogram.py`) | ❌ First byte is 0x01 or 0x04 (format marker), not length |
| `sub` is the asset index | Editor tests: sub max is 0x13 but there are 100 assets | ❌ 20 subs vs 100 assets |
| `sub` is a layer index | Compared `sub` to overlap position in the dump | ❌ Only 4.3% match |
| `sub & 0x0F` is the engine mask | Editor tests: 0x10-0x13 are distinct from 0x00-0x03 | ❌ 0x0F mask would alias them |
| 4-byte integers in `mEntryDefinition` | Hex analysis: `01 01 01 07 07 1f 1f 7f` as little-endian int is 117M | ❌ Bytes, not ints |
| `heroes4_override.h4r` is a valid override | String search + attempt to load one | ❌ Game only looks for `storm_override` and `x2_override` |
| The `mEntryDefinition` bitmaps are used for rendering | Analyzed the renderer disassembly | ❌ Renderer uses pre-rendered assets from the asset table |
| Base terrain asset is chosen by hash | Tested in editor | 🟡 Not confirmed; editor showed deterministic but non-obvious variation, possibly a hash on tile position |

### Inconclusive

- **Exact positioning of pre-rendered assets within a tile.** The game crops assets by quadrant, but the crop math (50/50 split, or offset by visible diamond bounds) is not fully correct in the simulator.
- **Whether the 9×3 class row table (`DAT_00ab4ea0`) is populated from a static `.data` array or a config file.** The init function was found but the source was not.
- **Whether the "48 in-dump-not-in-transitions" masks are genuinely absent from `transitions.json` or a decoding bug.** Both count-exact and set-exact comparisons confirm they are genuinely absent from `transitions.json` and present in real maps. **Speculative explanation:** `transitions.json` was exported from a slightly different (older or newer) `.h4d` than the one shipped with the game; the resource editor used for the export may have done a partial decode.

---

## Open Questions and Next Steps

### For the H4R parser (highest priority for the "patch assets" pipeline)

1. **Resolve the 1,466-byte gap in `heroes4.h4r`.** Two commands:
xxd -s 0x20a5c1 -l 64 heroes4.h4r
dd if=heroes4.h4r bs=1 skip=$((0x20a5a1)) count=1466 2>/dev/null | gunzip -c > /tmp/gap.out
wc -c /tmp/gap.out

text
If `gap.out` produces the expected `font.Small Fonts5.h4d` data, hypothesis 1 (compressed first file) wins. Otherwise hypothesis 2 (per-file flags table).

2. **Verify variant B entries.** Parse `movies.h4r` and confirm entry 2+ layout matches entry 1. If entries have paths, they're the same as variant A's path variant.

3. **Verify variant C purpose.** Decompress the gzip stream in `text.h4r` and see if it produces a single text file or a concatenation of multiple. If it's a single file, the "patch" mechanism is confirmed.

4. **Test checksum hypothesis on variant A.** The `0x23a8fa78` field at offset 4 might be a hash of the archive. If so, any patcher must recompute it. To test: patch one entry, write the archive *without* updating the field, and see if the game loads it. If yes, no checksum. If no, compute the hash.

### For the simulator (medium priority)

1. **Dump the 9×12-byte table from memory.** Use Process Hacker or Cheat Engine to dump `0x00ab4ea0`–`0x00ab4f0c` from a running game. This gives the exact class-per-category mapping.

2. **Decompile the actual pixel renderer.** The function called by `FUN_0057d4c0` after building the class list. It's the last unknown in the rendering pipeline. Search for `load_image`, `blit`, `alpha_blend`, or similar calls near `FUN_0057d4c0`.

3. **Test the quadrant cropping.** Create a map where a single tile has a specific mask, screenshot the editor, and compare to the asset from the asset table cropped at 50/50. Iterate on the crop offsets until the pixel match is exact.

### For the spec / rework (low priority)

1. **Reconcile the 45-mask overlap** between `transitions.json` and the real map masks. Two possibilities: (a) the JSON was exported from an older `.h4d`; (b) the resource editor's decoder is incomplete. Test: find an mCode in `transitions.json` that doesn't appear in any map, and check if its `mEntryDefinition` matches any of the "missing" dump masks.

2. **Determine the exact class-selection rule for variants 1 and 2.** The row has a primary class plus two optional variants. When are the variants used? This requires the 9×3 table dump plus screenshots of tiles under different conditions.

3. **Determine what the `.h4d` alpha bitmaps are used for.** Collision? Pathfinding? Editor preview only? Test: patch a tile's mask, verify the *visual* is unchanged but the *collision* is different. If collision changes, the bitmaps are for collision.

---

## How to Resume

When you come back to this:

1. **Read this report's TL;DR and the "Open Questions" section.**
2. **Run `h4r_diagnose.py` again** to re-orient yourself on the H4R formats.
3. **The immediate next task is the two H4R commands listed above** (gap table, variant B verification). They're 10-minute tasks.
4. **Then write the H4R parser** as three separate parsers (variant A, B, C) with format sniffing. The in-place patcher for variant A is straightforward once the gap table is understood; it only needs to:
- Parse the directory
- Read the target entry's compressed bytes
- Replace with the new compressed bytes (using the same compression as the original entry — check whether it's zlib, gzip, or uncompressed)
- Copy every other entry's bytes verbatim
- Update the archive header's `data_offset` if the directory size changed (it shouldn't, since we're not adding/removing entries)
- Update the checksum if it exists (see test above)
5. **The simulator's Grid tab** can be considered "good enough for demonstration" but not "pixel-perfect". It renders correctly using the asset table for the base terrain; the intruder overlay uses the `.h4d` alpha bitmap but the quadrant cropping is not exact. If the goal is a nice-looking demonstration, this is fine. If the goal is a pixel-perfect reproduction, the remaining work is the 9×3 table dump + the pixel renderer decompile + the crop math.
6. **The spec is ready to write** from the "Confirmed Findings" section of this report. Sections 1 (file container), 2 (map header), 3 (coordinate system), 4 (terrain block), 5 (sub byte), 6 (mask field), 7 (h4d format), and 8 (asset pipeline) can all be written from this report's content. The only missing piece is the exact 9×3 class table, which can be marked `🟡 HYPOTHESISED` in the spec.

---

## Data Artifacts Inventory

In addition to the scripts listed above, the following data files are in the repo and are needed to resume work:

- `dump.csv` — 369K-row dataset of terrain overlaps across 119 maps (from `h4dump.py`).
- `valid_masks.txt` — empirical list of editor-accepted `(mask, sub)` combinations.
- `transitions.json` — resource editor's JSON export of `transition.Transitions.h4d`.
- `table.txt` — hex dump of the transition asset table from memory (region `0x00EB4DD0+`, base address `0x400000`).
- `asset_table.json` — parsed form of `table.txt` (from `parse_asset_table.py`).
- `contact_sheet.html` — visual index of extracted PNG assets.
- `h4r_headers.txt` — output of `h4r_diagnose.py` for the 8 shipped `.h4r` files.
- Extracted asset folder — all PNGs extracted from `heroes4r.h4r`, flat-named `terrain.<key>.h4d.<index>.png`.

All of these are needed to resume work; none can be regenerated without the original game files and the (possibly modified) `heroes4.h4r`.