#!/usr/bin/env python3
"""
h4probe.py - Brute-force validity checker for HoMM4 tile masks and subs.

Generates test maps, patches a single tile, and optionally runs the map editor
to see if it crashes.

Usage (Linux, manual test):
    python3 h4probe.py base.h4c --outdir ./probes

Usage (Windows VM, automated test):
    python h4probe.py base.h4c --outdir C:\\probes --editor "C:\\Path\\To\\Editor.exe" --windows
"""

import argparse
import os
import subprocess
import sys
import time
import h4core as core

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base_map", help="Path to a clean .h4c map file")
    ap.add_argument("--outdir", default="probes", help="Directory to save test maps")
    ap.add_argument("--mask-start", type=lambda x: int(x, 0), default=0x00)
    ap.add_argument("--mask-end", type=lambda x: int(x, 0), default=0x1F) # Valid range is small, no need for 0xFF by default
    ap.add_argument("--sub-start", type=lambda x: int(x, 0), default=0x00)
    ap.add_argument("--sub-end", type=lambda x: int(x, 0), default=0x1F)
    ap.add_argument("--editor", help="Path to the map editor executable (Windows only)")
    ap.add_argument("--windows", action="store_true", help="Run in automated mode (requires --editor)")
    ap.add_argument("--terrain-base", type=lambda x: int(x, 0), default=0x0101, help="Base terrain hex (default grass lush)")
    ap.add_argument("--terrain-intr", type=lambda x: int(x, 0), default=0x000e, help="Intruder terrain hex (default enchanted stone)")
    args = ap.parse_args()

    if args.windows and not args.editor:
        print("Error: --windows requires --editor")
        sys.exit(1)

    os.makedirs(args.outdir, exist_ok=True)

    print(f"Loading base map: {args.base_map}")
    h4c = core.H4CFile(args.base_map)
    if not h4c.blobs or h4c.blobs[0].map is None:
        print("Error: Could not parse base map.")
        sys.exit(1)
    
    base_map = h4c.blobs[0].map
    print(f"Map size: {base_map.grid_size}x{base_map.grid_size}")

    # Find the top-left area of the map.
    # We want a tile near the top-left so the editor renders it immediately on load.
    # r=77, c=4 is a known safe spot in the 76x76 maps.
    # For map size small
    target_r, target_c = 39, 2
    tile_index = core.rc_to_index(target_r, target_c, base_map.grid_size)
    
    if tile_index is None:
        print(f"Warning: Could not find valid tile at r={target_r}, c={target_c}. Falling back to index 0.")
        tile_index = 0
    else:
        print(f"Patching tile at r={target_r}, c={target_c} (index {tile_index})")

    # Get the current tile to preserve its unk1/unk2 fields just in case
    base_tile = base_map.levels[0][tile_index]

    results_valid = []
    results_crash = []
    
    total = (args.mask_end - args.mask_start + 1) * (args.sub_end - args.sub_start + 1)
    count = 0

    for mask in range(args.mask_start, args.mask_end + 1):
        for sub in range(args.sub_start, args.sub_end + 1):
            count += 1
            sys.stdout.write(f"\rTesting mask 0x{mask:04x}, sub 0x{sub:02x} ({count}/{total}) ...")
            sys.stdout.flush()

            # Construct the patch.
            tile = {
                "terrain": args.terrain_base,
                "road": 0,
                "cave_stone": 0,
                "unk1": base_tile.get("unk1", 0),
                "unk2": base_tile.get("unk2", 8),
                "terrain_intersections": [(args.terrain_intr, mask, sub)],
                "road_intersections": []
            }

            try:
                new_map = core.patch_and_reparse(base_map, [(0, tile_index, tile)])
            except Exception as e:
                print(f"\nPatch failed for {mask:x}/{sub:x}: {e}")
                continue

            out_name = f"test_m{mask:04x}_s{sub:02x}.h4c"
            out_path = os.path.join(args.outdir, out_name)
            
            # Write the patched map
            try:
                core.write_h4c(h4c, 0, new_map.data, out_path)
            except Exception as e:
                print(f"\nWrite failed: {e}")
                continue

            if args.windows:
                # Automated testing
                try:
                    # Launch editor. We give it 2 seconds to open and render.
                    proc = subprocess.Popen([args.editor, out_path], 
                                            stdout=subprocess.DEVNULL, 
                                            stderr=subprocess.DEVNULL)
                    time.sleep(5.0)
                    
                    if proc.poll() is None:
                        # Still running, it didn't crash immediately
                        results_valid.append((mask, sub))
                        proc.terminate() # kill it
                        proc.wait()
                    else:
                        # It exited (crashed)
                        results_crash.append((mask, sub))
                except Exception as e:
                    print(f"\nFailed to launch editor: {e}")
                    break
            else:
                # Manual testing (just generate the files)
                pass

    print("\n\nDone.")
    if args.windows:
        print(f"Valid combinations: {len(results_valid)}")
        print(f"Crash combinations: {len(results_crash)}")
        with open(os.path.join(args.outdir, "valid_masks.txt"), "a") as f:
            for m, s in results_valid:
                f.write(f"0x{m:04x} 0x{s:02x}\n")
    else:
        print(f"Generated {total} files in {args.outdir}.")

if __name__ == "__main__":
    main()