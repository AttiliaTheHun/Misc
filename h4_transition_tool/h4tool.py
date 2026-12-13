#!/usr/bin/env python3
"""
h4tool.py - HoMM4 map & terrain transition explorer.
Stdlib only (tkinter).

Usage:  python3 h4tool.py [map.h4c] [transitions.json] [assets_folder]
"""
import sys
import os
import io
import contextlib
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import codeop
import random
import math
import json
import h4core as core


def hexdump(data, width=16, start=0, max_bytes=1 << 20):
    out = []
    n = min(len(data), max_bytes)
    for off in range(0, n, width):
        chunk = data[off:off + width]
        hx = " ".join(f"{b:02x}" for b in chunk).ljust(width * 3 - 1)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        out.append(f"{off + start:08x}  {hx}  |{asc}|")
    if n < len(data):
        out.append(f"  ... ({len(data) - n} more bytes)")
    return "\n".join(out)


# ================================================================ File tab

class FileTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        top = ttk.Frame(self); top.pack(fill="x", padx=4, pady=4)
        ttk.Button(top, text="Open .h4c...",
                   command=self.open_file).pack(side="left")
        ttk.Button(top, text="Open transitions JSON...",
                   command=self.open_transitions).pack(side="left", padx=4)
        ttk.Button(top, text="Open assets folder...",
                   command=self.open_assets).pack(side="left", padx=4)
        ttk.Button(top, text="Save patched .h4c as...",
                    command=lambda: self.app.tabs["Tiles"].save_h4c()
                    ).pack(side="left", padx=4)
        self.info = scrolledtext.ScrolledText(self, font=("Consolas", 10))
        self.info.pack(fill="both", expand=True, padx=4, pady=4)
        ttk.Label(self, text="Blobs (click to select):").pack(anchor="w", padx=4)
        self.blob_list = tk.Listbox(self, height=6, font=("Consolas", 10))
        self.blob_list.pack(fill="x", padx=4, pady=(0, 4))
        self.blob_list.bind("<<ListboxSelect>>", self.on_blob_select)

    def open_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("H4 campaign", "*.h4c"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.app.h4c = core.H4CFile(path)
        except Exception as e:
            messagebox.showerror("Error", f"Could not open:\n{e}")
            return
        self.info.delete("1.0", "end")
        self.info.insert("end", self.app.h4c.summary() + "\n")
        self.blob_list.delete(0, "end")
        for i, b in enumerate(self.app.h4c.blobs):
            tag = "OK" if b.map else "parse error"
            self.blob_list.insert("end",
                f"[{i}] @0x{b.offset:06x}  {len(b.payload)}B  {tag}")
        self.app.on_h4c_loaded()

    def open_transitions(self):
        path = filedialog.askopenfilename(
            filetypes=[("Transition JSON", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.app.transitions = core.TransitionFile(path)
        except Exception as e:
            messagebox.showerror("Error", f"Could not load transitions:\n{e}")
            return
        self.info.insert("end",
            f"\nLoaded transitions: {self.app.transitions.path}\n"
            f"  definitions: {self.app.transitions.names()}\n")
        self.app.on_transitions_loaded()

    def open_assets(self):
        folder = filedialog.askdirectory(title="Pick flat folder of terrain PNGs")
        if not folder:
            return
        self.app.assets = core.AssetLibrary(folder)
        self.info.insert("end",
            f"\nAssets loaded:\n{self.app.assets.summary()}\n")
        self.app.on_assets_loaded()

    def on_blob_select(self, _):
        sel = self.blob_list.curselection()
        if sel:
            self.app.select_blob(sel[0])


# ================================================================ Hex tab

class HexTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        top = ttk.Frame(self); top.pack(fill="x", padx=4, pady=4)
        ttk.Label(top, text="Source:").pack(side="left")
        self.source = ttk.Combobox(top, state="readonly",
                                   values=["raw .h4c", "blob payload"])
        self.source.current(1); self.source.pack(side="left", padx=4)
        self.source.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(top, text="Offset:").pack(side="left", padx=(12, 0))
        self.off_entry = ttk.Entry(top, width=10)
        self.off_entry.insert(0, "0"); self.off_entry.pack(side="left")
        self.off_entry.bind("<Return>", lambda e: self.refresh())
        ttk.Button(top, text="Go", command=self.refresh).pack(side="left", padx=4)
        ttk.Button(top, text="Jump to terrain",
                   command=self.jump_terrain).pack(side="left", padx=4)
        self.text = scrolledtext.ScrolledText(self, font=("Consolas", 10))
        self.text.pack(fill="both", expand=True, padx=4, pady=4)

    def refresh(self):
        try: off = int(self.off_entry.get(), 0)
        except ValueError: off = 0
        if self.source.get() == "raw .h4c" and self.app.h4c:
            data = self.app.h4c.raw
        elif self.app.blob is not None:
            data = self.app.blob.payload
        else:
            self.text.delete("1.0", "end")
            self.text.insert("end", "(nothing loaded)")
            return
        self.text.delete("1.0", "end")
        self.text.insert("end", hexdump(data[off:], start=off))

    def jump_terrain(self):
        if self.app.map and self.app.map.terrain_start is not None:
            self.off_entry.delete(0, "end")
            self.off_entry.insert(0, hex(self.app.map.terrain_start))
            self.source.set("blob payload")
            self.refresh()

# ================================================================ Tile tab

class TileTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._terr_rows = []   # list of dicts: {"frame": ..., "terrain": var, "mask": var, "sub": var}
        self._road_rows = []

        # ---- navigation row 1 (unchanged) ----
        row1 = ttk.Frame(self); row1.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(row1, text="Level:").pack(side="left")
        self.level_var = tk.IntVar(value=0)
        lvl_spin = ttk.Spinbox(row1, from_=0, to=1, width=3,
                               textvariable=self.level_var, command=self.show)
        lvl_spin.pack(side="left")
        lvl_spin.bind("<Return>", lambda e: self.show())

        ttk.Label(row1, text="Index:").pack(side="left", padx=(12, 0))
        self.idx_var = tk.IntVar(value=0)
        self.idx_spin = ttk.Spinbox(row1, from_=0, to=0, width=10,
                                    textvariable=self.idx_var, command=self.show)
        self.idx_spin.pack(side="left")
        self.idx_spin.bind("<Return>", lambda e: self.show())
        ttk.Button(row1, text="Show", command=self.show).pack(side="left", padx=4)

        # ---- navigation row 2 (unchanged) ----
        row2 = ttk.Frame(self); row2.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(row2, text="Frame (r,c):").pack(side="left")
        self.row_var = tk.IntVar(value=1)
        row_spin = ttk.Spinbox(row2, from_=1, to=999, width=4,
                               textvariable=self.row_var, command=self.find_by_rc)
        row_spin.pack(side="left")
        row_spin.bind("<Return>", lambda e: self.find_by_rc())
        ttk.Label(row2, text=",").pack(side="left")
        self.col_var = tk.IntVar(value=38)
        col_spin = ttk.Spinbox(row2, from_=1, to=999, width=4,
                               textvariable=self.col_var, command=self.find_by_rc)
        col_spin.pack(side="left")
        col_spin.bind("<Return>", lambda e: self.find_by_rc())
        ttk.Button(row2, text="Go to rc",
                   command=self.find_by_rc).pack(side="left", padx=4)
        ttk.Label(row2, text="| Screen (u,v):").pack(side="left", padx=(12, 0))
        self.u_var = tk.IntVar(value=37)
        ttk.Spinbox(row2, from_=-999, to=999, width=4,
                    textvariable=self.u_var, command=self.find_by_uv
                    ).pack(side="left")
        ttk.Label(row2, text=",").pack(side="left")
        self.v_var = tk.IntVar(value=39)
        ttk.Spinbox(row2, from_=-999, to=999, width=4,
                    textvariable=self.v_var, command=self.find_by_uv
                    ).pack(side="left")
        ttk.Button(row2, text="Go to uv",
                   command=self.find_by_uv).pack(side="left", padx=4)

        # ---- description ----
        self.text = scrolledtext.ScrolledText(self, font=("Consolas", 10),
                                              height=14)
        self.text.pack(fill="both", expand=True, padx=4, pady=4)

        # ---- patch panel ----
        patch = ttk.LabelFrame(self, text="Patch this tile")
        patch.pack(fill="x", padx=4, pady=(0, 4))

        base = ttk.Frame(patch); base.pack(fill="x", padx=4, pady=4)
        ttk.Label(base, text="Terrain:").pack(side="left")
        self.p_terrain = tk.StringVar()
        ttk.Entry(base, textvariable=self.p_terrain, width=8).pack(side="left", padx=2)
        ttk.Label(base, text="Road:").pack(side="left", padx=(8, 0))
        self.p_road = tk.StringVar()
        ttk.Entry(base, textvariable=self.p_road, width=4).pack(side="left", padx=2)
        ttk.Label(base, text="Cave/stone:").pack(side="left", padx=(8, 0))
        self.p_cave = tk.StringVar()
        ttk.Entry(base, textvariable=self.p_cave, width=8).pack(side="left", padx=2)
        ttk.Label(base, text="unk1:").pack(side="left", padx=(8, 0))
        self.p_unk1 = tk.StringVar()
        ttk.Entry(base, textvariable=self.p_unk1, width=6).pack(side="left", padx=2)
        ttk.Label(base, text="unk2:").pack(side="left", padx=(8, 0))
        self.p_unk2 = tk.StringVar()
        ttk.Entry(base, textvariable=self.p_unk2, width=6).pack(side="left", padx=2)
        ttk.Label(base, text="(hex, e.g. 0101)").pack(side="left", padx=(4, 0))

        # ---- terrain overlaps ----
        terr_box = ttk.LabelFrame(patch, text="Terrain overlaps")
        terr_box.pack(fill="x", padx=4, pady=2)
        self.terr_box = terr_box
        ttk.Button(terr_box, text="+ Add overlap",
                   command=self.add_terr_row).pack(anchor="w", padx=4, pady=2)

        # ---- road overlaps ----
        road_box = ttk.LabelFrame(patch, text="Road overlaps")
        road_box.pack(fill="x", padx=4, pady=2)
        self.road_box = road_box
        ttk.Button(road_box, text="+ Add road overlap",
                   command=self.add_road_row).pack(anchor="w", padx=4, pady=2)

        # ---- actions ----
        actions = ttk.Frame(patch); actions.pack(fill="x", padx=4, pady=4)
        ttk.Button(actions, text="Apply patch",
                   command=self.apply_patch).pack(side="left")
        ttk.Button(actions, text="Revert to file",
                   command=self.revert).pack(side="left", padx=4)
        ttk.Button(actions, text="Save .h4c as...",
                   command=self.save_h4c).pack(side="left", padx=4)
        self.status = ttk.Label(actions, text="", foreground="#888")
        self.status.pack(side="left", padx=12)

    # ---------- navigation ----------

    def update_range(self):
        if self.app.map:
            self.idx_spin.configure(to=self.app.map.num_tiles - 1)

    def show(self):
        if self.app.map is None:
            self._set("(no map loaded)"); return
        lvl, idx = self.level_var.get(), self.idx_var.get()
        if not (0 <= lvl < len(self.app.map.levels)):
            self._set(f"invalid level {lvl}"); return
        if not (0 <= idx < len(self.app.map.levels[lvl])):
            self._set(f"invalid tile index {idx}"); return
        t = self.app.map.levels[lvl][idx]
        rc = core.tile_rc(idx, self.app.map.grid_size)
        self._set(self.app.map.describe_tile(lvl, idx))
        if rc:
            self.row_var.set(rc[0]); self.col_var.set(rc[1])
            u, v = core.tile_uv(rc[0], rc[1])
            self.u_var.set(u); self.v_var.set(v)
        self._load_tile_into_panel(t)

    def find_by_rc(self):
        if self.app.map is None: return
        row, col = self.row_var.get(), self.col_var.get()
        idx = core.rc_to_index(row, col, self.app.map.grid_size)
        if idx is None:
            self._set(f"No valid tile at frame ({row}, {col})"); return
        self.idx_var.set(idx); self.show()

    def find_by_uv(self):
        if self.app.map is None: return
        u, v = self.u_var.get(), self.v_var.get()
        rc = core.uv_to_rc(u, v)
        if rc is None:
            self._set(f"No tile at screen ({u}, {v}) (u+v must be even)")
            return
        self.row_var.set(rc[0]); self.col_var.set(rc[1]); self.find_by_rc()

    def goto(self, level, index):
        """Called by Grid tab when opening a tile for editing."""
        self.level_var.set(level)
        self.idx_var.set(index)
        self.show()

    def _set(self, s):
        self.text.delete("1.0", "end")
        self.text.insert("end", s)

    # ---------- patch panel ----------

    def _load_tile_into_panel(self, t):
        self.p_terrain.set(f"{t['terrain']:04x}")
        self.p_road.set(f"{t['road']:02x}")
        self.p_cave.set(f"{t['cave_stone']:04x}")
        self.p_unk1.set(f"{t.get('unk1', 0):04x}")
        self.p_unk2.set(f"{t.get('unk2', 8):04x}")

        # Clear existing rows
        for row in self._terr_rows + self._road_rows:
            row["frame"].destroy()
        self._terr_rows.clear(); self._road_rows.clear()

        for tc, mc, sb in t.get("terrain_intersections", []):
            self._add_terr_row(tc, mc, sb)
        for rc, mc, sb in t.get("road_intersections", []):
            self._add_road_row(rc, mc, sb)

    def add_terr_row(self):
        self._add_terr_row(0x0001, 0x0000, 0x00)

    def _add_terr_row(self, tc, mc, sb):
        f = ttk.Frame(self.terr_box)
        f.pack(fill="x", padx=4, pady=1)
        ttk.Label(f, text="terrain").pack(side="left")
        terr = tk.StringVar(value=f"{tc:04x}")
        ttk.Entry(f, textvariable=terr, width=8).pack(side="left", padx=2)
        ttk.Label(f, text="mask").pack(side="left")
        mask = tk.StringVar(value=f"{mc:04x}")
        ttk.Entry(f, textvariable=mask, width=8).pack(side="left", padx=2)
        ttk.Label(f, text="sub").pack(side="left")
        sub = tk.StringVar(value=f"{sb:02x}")
        ttk.Entry(f, textvariable=sub, width=4).pack(side="left", padx=2)
        row = {"frame": f, "terrain": terr, "mask": mask, "sub": sub}
        self._terr_rows.append(row)
        ttk.Button(f, text="x",
                   command=lambda r=row, box="terr": self._remove_row(r, box)
                   ).pack(side="left", padx=2)

    def add_road_row(self):
        self._add_road_row(0x02, 0x0000, 0x0a)

    def _add_road_row(self, rc, mc, sb):
        f = ttk.Frame(self.road_box)
        f.pack(fill="x", padx=4, pady=1)
        ttk.Label(f, text="road").pack(side="left")
        road = tk.StringVar(value=f"{rc:02x}")
        ttk.Entry(f, textvariable=road, width=4).pack(side="left", padx=2)
        ttk.Label(f, text="mask").pack(side="left")
        mask = tk.StringVar(value=f"{mc:04x}")
        ttk.Entry(f, textvariable=mask, width=8).pack(side="left", padx=2)
        ttk.Label(f, text="sub").pack(side="left")
        sub = tk.StringVar(value=f"{sb:02x}")
        ttk.Entry(f, textvariable=sub, width=4).pack(side="left", padx=2)
        row = {"frame": f, "road": road, "mask": mask, "sub": sub}
        self._road_rows.append(row)
        ttk.Button(f, text="x",
                   command=lambda r=row, box="road": self._remove_row(r, box)
                   ).pack(side="left", padx=2)

    def _remove_row(self, row, box):
        row["frame"].destroy()
        if box == "terr":
            self._terr_rows.remove(row)
        else:
            self._road_rows.remove(row)

    def _read_patch(self):
        """Read the panel fields into a patch dict. Free-form; bad hex → error."""
        def h(s): return int(s, 16)
        patch = {
            "terrain": h(self.p_terrain.get()),
            "road": h(self.p_road.get()),
            "cave_stone": h(self.p_cave.get()),
            "unk1": h(self.p_unk1.get()),
            "unk2": h(self.p_unk2.get()),
            "terrain_intersections": [
                (h(r["terrain"].get()), h(r["mask"].get()), h(r["sub"].get()))
                for r in self._terr_rows
            ],
            "road_intersections": [
                (h(r["road"].get()), h(r["mask"].get()), h(r["sub"].get()))
                for r in self._road_rows
            ],
        }
        return patch

    def apply_patch(self):
        if self.app.map is None:
            self.status.configure(text="no map loaded"); return
        lvl, idx = self.level_var.get(), self.idx_var.get()
        try:
            patch = self._read_patch()
            new_map = core.patch_and_reparse(self.app.map, [(lvl, idx, patch)])
        except Exception as e:
            self.status.configure(text=f"error: {e}"); return
        self.app.map = new_map
        if self.app.blob is not None:
            self.app.blob.map = new_map
        self.tabs_refresh()
        self.status.configure(text=f"patched L{lvl} idx={idx}")

    def revert(self):
        if not (self.app.h4c and self.app.blob):
            self.status.configure(text="no file to revert to"); return
        try:
            idx = self.app.h4c.blobs.index(self.app.blob)
            fresh = core.H4CFile(self.app.h4c.path)
            self.app.h4c = fresh
            self.app.select_blob(idx)
        except Exception as e:
            self.status.configure(text=f"error: {e}"); return
        self.status.configure(text="reloaded from file")

    def save_h4c(self):
        if not (self.app.h4c and self.app.map):
            self.status.configure(text="no map to save"); return
        if len(self.app.h4c.blobs) != 1:
            # For campaigns we'd need to update size fields; skip for now.
            self.status.configure(
                text="only single-blob files can be saved safely")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".h4c",
            filetypes=[("H4 map", "*.h4c"), ("All files", "*.*")])
        if not path: return
        try:
            core.write_h4c(self.app.h4c, 0, self.app.map.data, path)
        except Exception as e:
            self.status.configure(text=f"save error: {e}"); return
        self.status.configure(text=f"saved {path}")

    def tabs_refresh(self):
        """Refresh views that depend on the map."""
        self.show()
        if hasattr(self.app.tabs.get("Grid"), "recenter"):
            self.app.tabs["Grid"].recenter()
        self.app.tabs["Console"].refresh_namespace()

# ================================================================ Sweep Dialog
# ================================================================ Sweep Dialog

class SweepDialog(tk.Toplevel):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("Generate Sweep Test Map")
        self.geometry("450x380")
        self.resizable(False, False)
        
        self.transient(parent)
        self.grab_set()

        frm = ttk.Frame(self, padding=10)
        frm.pack(fill="both", expand=True)

        self.var_terrain = tk.StringVar(value="0101")
        self.var_intruder = tk.StringVar(value="000e")
        
        self.var_row = tk.IntVar(value=38)
        self.var_col = tk.IntVar(value=20)  
        
        self.var_rows = tk.IntVar(value=10)
        self.var_cols = tk.IntVar(value=9)
        
        self.var_sweep = tk.StringVar(value="sub")
        self.var_fixed = tk.StringVar(value="000f") 
        self.var_start = tk.StringVar(value="00")
        self.var_end = tk.StringVar(value="13")
        
        # Hardcoded safe masks from the map dump
        self.safe_masks = [
            0x0000, 0x0001, 0x0002, 0x0003, 0x0004, 0x0005, 0x0006, 0x0007, 0x0008, 0x0009,
            0x000a, 0x000b, 0x000c, 0x000d, 0x000e, 0x000f, 0x0010, 0x0011, 0x0012, 0x0013,
            0x0014, 0x0015, 0x0016, 0x0017, 0x0018, 0x0019, 0x001a, 0x001b, 0x001c, 0x001d,
            0x001e, 0x001f, 0x0020, 0x0021, 0x0022, 0x0023, 0x0024, 0x0025, 0x0026, 0x0027,
            0x0028, 0x0029, 0x002a, 0x002b, 0x002c, 0x002d, 0x002e, 0x002f, 0x0030, 0x0031,
            0x0032, 0x0033, 0x0034, 0x0035, 0x0036, 0x0037, 0x0038, 0x0039, 0x003a, 0x003b,
            0x003c, 0x003d, 0x003e, 0x003f, 0x0040, 0x0041, 0x0042, 0x0043, 0x0044, 0x0045,
            0x0046, 0x0047, 0x0048, 0x0049, 0x004a, 0x004b, 0x004c, 0x004d, 0x004e, 0x004f,
            0x0050, 0x0051, 0x0052, 0x0053, 0x0054, 0x0055, 0x0056, 0x0057, 0x0058, 0x0059,
            0x005a, 0x005b, 0x005c
        ]


        self.var_mode = tk.StringVar(value="raw") # "raw", "safe_masks"

        # --- Layout ---
        ttk.Label(frm, text="Base Terrain (hex):").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(frm, textvariable=self.var_terrain, width=10).grid(row=0, column=1, sticky="w")
        
        ttk.Label(frm, text="Intruder Terrain (hex):").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(frm, textvariable=self.var_intruder, width=10).grid(row=1, column=1, sticky="w")

        ttk.Label(frm, text="Top-Left Position (r,c):").grid(row=2, column=0, sticky="w", pady=2)
        pos_frm = ttk.Frame(frm)
        pos_frm.grid(row=2, column=1, sticky="w")
        ttk.Spinbox(pos_frm, from_=1, to=999, width=4, textvariable=self.var_row).pack(side="left")
        ttk.Label(pos_frm, text=",").pack(side="left", padx=2)
        ttk.Spinbox(pos_frm, from_=1, to=999, width=4, textvariable=self.var_col).pack(side="left")

        ttk.Separator(frm, orient="horizontal").grid(row=3, column=0, columnspan=2, sticky="ew", pady=10)

        ttk.Label(frm, text="Grid Size (Rows x Cols):").grid(row=4, column=0, sticky="w", pady=2)
        grid_frm = ttk.Frame(frm)
        grid_frm.grid(row=4, column=1, sticky="w")
        ttk.Spinbox(grid_frm, from_=1, to=20, width=4, textvariable=self.var_rows).pack(side="left")
        ttk.Label(grid_frm, text="x").pack(side="left", padx=4)
        ttk.Spinbox(grid_frm, from_=1, to=20, width=4, textvariable=self.var_cols).pack(side="left")

        ttk.Label(frm, text="Sweep Mode:").grid(row=5, column=0, sticky="w", pady=2)
        mode_frm = ttk.Frame(frm)
        mode_frm.grid(row=5, column=1, sticky="w")
        ttk.Radiobutton(mode_frm, text="Raw Hex Range", variable=self.var_mode, value="raw", command=self._update_ui).pack(side="left")
        ttk.Radiobutton(mode_frm, text="All 93 masks", variable=self.var_mode, value="safe_masks", command=self._update_ui).pack(side="left")

        self.lbl_sweep = ttk.Label(frm, text="Sweep Axis:")
        self.lbl_sweep.grid(row=7, column=0, sticky="w", pady=2)
        self.sweep_frm = ttk.Frame(frm)
        self.sweep_frm.grid(row=7, column=1, sticky="w")
        ttk.Radiobutton(self.sweep_frm, text="Columns", variable=self.var_sweep, value="sub", command=self._update_ui).pack(side="left")
        ttk.Radiobutton(self.sweep_frm, text="Rows", variable=self.var_sweep, value="mask", command=self._update_ui).pack(side="left")

        self.lbl_fixed = ttk.Label(frm, text="Fixed Mask (hex):")
        self.lbl_fixed.grid(row=8, column=0, sticky="w", pady=2)
        ttk.Entry(frm, textvariable=self.var_fixed, width=10).grid(row=8, column=1, sticky="w")

        self.lbl_range = ttk.Label(frm, text="Sweep Range (hex):")
        self.lbl_range.grid(row=9, column=0, sticky="w", pady=2)
        self.range_frm = ttk.Frame(frm)
        self.range_frm.grid(row=9, column=1, sticky="w")
        ttk.Entry(self.range_frm, textvariable=self.var_start, width=4).pack(side="left")
        ttk.Label(self.range_frm, text="to").pack(side="left", padx=4)
        ttk.Entry(self.range_frm, textvariable=self.var_end, width=4).pack(side="left")

        ttk.Separator(frm, orient="horizontal").grid(row=10, column=0, columnspan=2, sticky="ew", pady=10)

        btn_frm = ttk.Frame(frm)
        btn_frm.grid(row=11, column=0, columnspan=2, sticky="e")
        ttk.Button(btn_frm, text="Cancel", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(btn_frm, text="Generate & Save...", command=self._generate).pack(side="left")

        self._update_ui()

    def _update_ui(self):
        if self.var_mode.get() == "safe_masks":
            self.lbl_sweep.grid_remove()
            self.sweep_frm.grid_remove()
            self.lbl_fixed.grid_remove()
            self.lbl_range.grid_remove()
            self.range_frm.grid_remove()
        else:
            self.lbl_sweep.grid()
            self.sweep_frm.grid()
            self.lbl_fixed.grid()
            self.lbl_range.grid()
            self.range_frm.grid()
            
            if self.var_sweep.get() == "sub":
                self.lbl_fixed.configure(text="Fixed Mask (hex):")
            else:
                self.lbl_fixed.configure(text="Fixed Sub (hex):")

    def _generate(self):
        if not self.app.map:
            messagebox.showerror("Error", "No map loaded.", parent=self)
            return

        try:
            base_t = int(self.var_terrain.get(), 16)
            intr_t = int(self.var_intruder.get(), 16)
            r = self.var_row.get()
            c = self.var_col.get()
            n_rows = self.var_rows.get()
            n_cols = self.var_cols.get()
        except ValueError as e:
            messagebox.showerror("Error", f"Invalid terrain hex: {e}", parent=self)
            return

        patches = []
        
        if self.var_mode.get() == "safe_masks":
            # Sweep masks 0 to 92, sub fixed at 0
            total = n_rows * n_cols
            masks = list(range(93))
            
            if len(masks) < total:
                masks += [0] * (total - len(masks))
            else:
                masks = masks[:total]
                
            for y in range(n_rows):
                for x in range(n_cols):
                    tc = c + x
                    tr = r + y
                    idx = core.rc_to_index(tr, tc, self.app.map.grid_size)
                    if idx is None: continue
                    
                    m = masks[y * n_cols + x]
                    s = 0  # <--- FIXED SUB HERE
                    
                    tile = {
                        "terrain": base_t, "road": 0, "cave_stone": 0,
                        "unk1": 0, "unk2": 8,
                        "terrain_intersections": [(intr_t, m, s)],
                        "road_intersections": []
                    }
                    patches.append((0, idx, tile))

        else:
            try:
                fixed = int(self.var_fixed.get(), 16)
                start_v = int(self.var_start.get(), 16)
                end_v = int(self.var_end.get(), 16)
            except ValueError as e:
                messagebox.showerror("Error", f"Invalid hex value: {e}", parent=self)
                return

            if start_v > end_v:
                messagebox.showerror("Error", "Start must be <= End.", parent=self)
                return

            val_range = list(range(start_v, end_v + 1))
            
            if self.var_sweep.get() == "sub":
                if len(val_range) < n_cols:
                    if len(val_range) != 1:
                        messagebox.showerror("Error", "Sweep range is shorter than columns.")
                        return
                    sweep_vals = [val_range[0]]
                else:
                    sweep_vals = val_range[:n_cols]
            else:
                if len(val_range) < n_rows:
                    if len(val_range) != 1: 
                        messagebox.showerror("Error", "Sweep range is shorter than rows.")
                        return
                    sweep_vals = [val_range[0]]
                else:
                    sweep_vals = val_range[:n_rows]

            for y in range(n_rows):
                for x in range(n_cols):
                    tc = c + x
                    tr = r + y
                    idx = core.rc_to_index(tr, tc, self.app.map.grid_size)
                    if idx is None: continue

                    if self.var_sweep.get() == "sub":
                        mask = fixed
                        if len(sweep_vals) == 1:
                            sub = sweep_vals[0]
                        else:
                            sub = sweep_vals[x]
                    else:
                        if len(sweep_vals) == 1:
                            mask = sweep_vals[0]
                        else:
                            mask = sweep_vals[y]
                        sub = fixed

                    tile = {
                        "terrain": base_t, "road": 0, "cave_stone": 0,
                        "unk1": 0, "unk2": 8,
                        "terrain_intersections": [(intr_t, mask, sub)],
                        "road_intersections": []
                    }
                    patches.append((0, idx, tile))

        try:
            new_map = core.patch_and_reparse(self.app.map, patches)
            self.app.map = new_map
            if self.app.blob is not None:
                self.app.blob.map = new_map
        except Exception as e:
            messagebox.showerror("Error", f"Patch failed: {e}", parent=self)
            return

        path = filedialog.asksaveasfilename(
            parent=self,
            title="Save Sweep Map",
            defaultextension=".h4c",
            filetypes=[("H4 map", "*.h4c"), ("All files", "*.*")]
        )
        
        if path:
            try:
                core.write_h4c(self.app.h4c, 0, self.app.map.data, path)
                messagebox.showinfo("Success", f"Saved to {path}", parent=self)
                self.destroy()
            except Exception as e:
                messagebox.showerror("Error", f"Could not save: {e}", parent=self)
        else:
            self.app.tabs["Tiles"].show()
            self.app.tabs["Grid"].recenter()
            self.app.tabs["Console"].refresh_namespace()
            self.destroy()
# ================================================================ Grid tab

class GridTab(ttk.Frame):
    """
    9x9 window of the map. Draws the base terrain and procedurally generates
    the transition overlays using the transition file's mEntryDefinition.
    """
    PALETTE = [0x0101, 0x0001, 0x0006, 0x0106, 0x0000, 0x0100,
               0x0002, 0x0005, 0x0007, 0x0010]
    QUAD_INFO = [(-1, 0, "TL", 111), (0, -1, "TR", 212),
                 (0, 1, "BL", 133), (1, 0, "BR", 1003)]

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.center = (41, 18)
        self.W = self.H = 9
        self.hw, self.hh = 30, 17
        self.origin = (500, 200)
        self.zoom_var = tk.IntVar(value=2)
        self._images = []
        self._pil_cache = {}
        self.grid = self._blank_grid()

        # Rendering parameters
        self.shape_w = tk.IntVar(value=16)
        self.shape_h = tk.IntVar(value=10)
        self.y_scale = tk.IntVar(value=50)
        self.show_hitboxes = tk.BooleanVar(value=False)

        self._build_controls()
        self._build_canvas()
        self.after(150, self.redraw)

    # -- model ----------------------------------------------------------------
    def _blank_grid(self):
        return [[{"terrain": 0x0101, "overlaps": [], "real": False, "rc": (0,0)}
                 for _ in range(self.W)] for _ in range(self.H)]

    def load_from_map(self, centre):
        self.center = centre
        if self.app.map is None:
            self.grid = self._blank_grid()
            return
        m = self.app.map
        cr, cc = centre
        half = self.W // 2
        grid = self._blank_grid()
        for ly in range(self.H):
            for lx in range(self.W):
                r = cr - half + ly
                c = cc - half + lx
                idx = core.rc_to_index(r, c, m.grid_size)
                if idx is None or idx >= len(m.levels[0]):
                    continue
                t = m.levels[0][idx]
                grid[ly][lx] = {
                    "terrain": t["terrain"],
                    "overlaps": list(t["terrain_intersections"]),
                    "real": True,
                    "index": idx,
                    "rc": (r, c),
                }
        self.grid = grid


    # -- controls -------------------------------------------------------------
    def _build_controls(self):
        row1 = ttk.Frame(self); row1.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(row1, text="Centre (r,c):").pack(side="left")
        self.crow_var = tk.IntVar(value=self.center[0])
        ttk.Spinbox(row1, from_=1, to=999, width=4, textvariable=self.crow_var, command=self.recenter).pack(side="left")
        ttk.Label(row1, text=",").pack(side="left")
        self.ccol_var = tk.IntVar(value=self.center[1])
        ttk.Spinbox(row1, from_=1, to=999, width=4, textvariable=self.ccol_var, command=self.recenter).pack(side="left")
        ttk.Button(row1, text="Recentre", command=self.recenter).pack(side="left", padx=4)

        ttk.Label(row1, text="| Class:").pack(side="left", padx=(12, 0))
        self.def_var = tk.StringVar(value="land 1")
        self.def_combo = ttk.Combobox(row1, textvariable=self.def_var, state="readonly", width=12, values=["land 1"])
        self.def_combo.pack(side="left")
        self.def_combo.bind("<<ComboboxSelected>>", lambda e: self.redraw())

        ttk.Label(row1, text="Base variant:").pack(side="left", padx=(12, 0))
        self.base_asset_var = tk.IntVar(value=22)
        ttk.Spinbox(row1, from_=0, to=99, width=4, textvariable=self.base_asset_var, command=self.redraw).pack(side="left")

        row2 = ttk.Frame(self); row2.pack(fill="x", padx=4, pady=(4, 4))
        ttk.Label(row2, text="Sub byte:").pack(side="left")
        self.sub_byte_var = tk.IntVar(value=1)
        ttk.Spinbox(row2, from_=0, to=19, width=3, textvariable=self.sub_byte_var, command=lambda: (self._recompute_overlays(), self.redraw())).pack(side="left")

        ttk.Label(row2, text="| Shape W:").pack(side="left", padx=(12, 0))
        ttk.Spinbox(row2, from_=2, to=32, width=3, textvariable=self.shape_w, command=self.redraw).pack(side="left")
        
        ttk.Label(row2, text="Shape H:").pack(side="left", padx=(8, 0))
        ttk.Spinbox(row2, from_=2, to=32, width=3, textvariable=self.shape_h, command=self.redraw).pack(side="left")
        
        ttk.Label(row2, text="Y Scale:").pack(side="left", padx=(8, 0))
        ttk.Spinbox(row2, from_=1, to=100, width=4, textvariable=self.y_scale, command=self.redraw).pack(side="left")

        ttk.Label(row2, text="| Zoom:").pack(side="left", padx=(12, 0))
        ttk.Spinbox(row2, from_=1, to=8, width=3, textvariable=self.zoom_var, command=self.redraw).pack(side="left")

        ttk.Checkbutton(row2, text="Show hitboxes", variable=self.show_hitboxes, command=self.redraw).pack(side="left", padx=(12, 0))

    def _build_canvas(self):
        self.canvas = tk.Canvas(self, bg="#1a1a1a")
        self.canvas.pack(fill="both", expand=True, padx=4, pady=4)
        self.canvas.bind("<Button-1>", lambda e: self.on_click(e, +1))
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Configure>", lambda e: self._recenter())

    def _on_right_click(self, e):
        hit = self._tile_at(e.x, e.y)
        if not hit: return
        self._cycle_tile(hit, -1)

    def _tile_at(self, px, py):
        for ly in range(self.H):
            for lx in range(self.W):
                cx, cy = self.iso(lx, ly)
                if self.inside(px, py, cx, cy): return lx, ly
        return None

    def _cycle_tile(self, hit, delta):
        lx, ly = hit
        cur = self.grid[ly][lx]["terrain"]
        try: i = self.PALETTE.index(cur)
        except ValueError: i = 0
        self.grid[ly][lx]["terrain"] = self.PALETTE[(i + delta) % len(self.PALETTE)]
        self._recompute_overlays()
        self.redraw()

    def _open_in_tile_tab(self, tile):
        t = self.app.tabs["Tiles"]
        t.goto(0, tile["index"])
        self.app.nb.select(t)

    # -- geometry & interaction -----------------------------------------------
    @property
    def HW(self): return self.hw * self.zoom_var.get()
    @property
    def HH(self): return self.hh * self.zoom_var.get()

    def iso(self, lx, ly):
        ox, oy = self.origin
        return ox + (lx - ly) * self.HW, oy + (lx + ly) * self.HH

    def diamond(self, cx, cy):
        return [(cx, cy - self.HH), (cx + self.HW, cy), (cx, cy + self.HH), (cx - self.HW, cy)]

    def inside(self, px, py, cx, cy):
        # We only hit-test the geometric diamond, not the image bbox.
        # The image is aligned to this diamond, so it feels natural.
        return abs(px - cx) / self.HW + abs(py - cy) / self.HH <= 1.0

    def _recenter(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 50 or h < 50: return
        self.origin = (w // 2, h // 2 - 4 * self.HH)
        self.redraw()

    def recenter(self):
        self.load_from_map((self.crow_var.get(), self.ccol_var.get()))
        self._recompute_overlays()
        self.redraw()

    def on_click(self, e, delta):
        for ly in range(self.H):
            for lx in range(self.W):
                cx, cy = self.iso(lx, ly)
                if self.inside(e.x, e.y, cx, cy):
                    self._cycle_tile((lx, ly), delta)
                    return

    # -- assets ---------------------------------------------------------------

    def _get_pil_image(self, path):
        if path in self._pil_cache: return self._pil_cache[path]
        try:
            img = Image.open(path).convert("RGBA")
            self._pil_cache[path] = img
            return img
        except Exception:
            return None

    def _get_quad_for_mcode(self, packed_mcode):
        # We can use the QUAD_INFO to find the closest match.
        # For a perfect match, we'd need to decode the bits, but this is a start.
        if packed_mcode == 0x001f: return "TL" # 133
        if packed_mcode == 0x0026: return "TR" # 212
        if packed_mcode == 0x0043: return "BR" # 1003
        if packed_mcode == 0x0015: return "BL" # 111 (doc says 1f is BL, but let's map them visually)
        
        # If it's a complex mask, we just default to BR for now
        return "BR"

    def _render_overlay_bitmap(self, intr_terrain, entry_data):
        """Render the intruding terrain through the alpha bitmap."""
        # entry_data = [dtype, b0, b1, ...]
        dtype = entry_data[0]
        payload = entry_data[1:]
        
        if dtype == 0x01:
            W, H = 16, 10    # confirmed by w16_skip1 test
        elif dtype == 0x04:
            W, H = 32, 17    # best guess; adjust after testing
        else:
            return None
        
        # Build the mask
        mask = Image.new("L", (W, H), 0)
        for i in range(min(len(payload), W*H)):
            x, y = i % W, i // W
            mask.putpixel((x, y), payload[i])
        
        # Scale up to 100x100 (tile canvas size)
        mask = mask.resize((100, 100), Image.NEAREST)
        
        # Get the intruder texture
        intr_name = core.TERRAIN_NAMES.get(intr_terrain, "")
        key = self.app.assets.lookup(intr_name)
        if not key: return None
        path = self.app.assets.get(key, self.base_asset_var.get())
        if not path: return None
        tex = self._get_pil_image(path)
        if not tex: return None
        
        # Composite texture through the mask
        overlay = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        overlay.paste(tex, (0, 0), mask)
        return overlay

    def _render_procedural_overlay(self, intr_terrain, packed_mcode, sub):
        intr_name = core.TERRAIN_NAMES.get(intr_terrain, "")
        lib = self.app.assets
        if not lib: return None
        key = lib.lookup(intr_name)
        if not key: return None
        
        # Get the alpha bitmap from the .h4d
        mcode_dec = core.short_to_mcode(packed_mcode)
        def_name = self.def_var.get()
        if not self.app.transitions: return None
        entry = self.app.transitions.entries_by_mcode(def_name).get(mcode_dec)
        if entry is None: return None
        
        dtype = entry[0]
        payload = entry[1:]
        
        if dtype == 0x01:
            W, H = 16, 10
        elif dtype == 0x04:
            W, H = 32, 17
        else:
            return None
        
        # Build the mask
        mask = Image.new("L", (W, H), 0)
        for i in range(min(len(payload), W*H)):
            x, y = i % W, i // W
            mask.putpixel((x, y), payload[i])
        
        # Scale up to 100x100
        mask = mask.resize((100, 100), Image.NEAREST)
        
        # Get the intruder texture (use the full diamond or a noodle)
        intr_idx = self._pick_base_asset(key)
        tex = self._get_pil_image(lib.get(key, intr_idx))
        if not tex: return None
        
        # Composite
        overlay = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        overlay.paste(tex, (0, 0), mask)
        return overlay

    def _quadrant_for_digit(self, digit_index):
        """Map digit position (0=TL, 1=TR, 2=BL, 3=BR) to a crop box in 100x100."""
        crops = {
            0: (0, 0, 50, 50),      # TL: top-left
            1: (50, 0, 100, 50),    # TR: top-right
            2: (0, 50, 50, 100),    # BL: bottom-left
            3: (50, 50, 100, 100),  # BR: bottom-right
        }
        return crops[digit_index]


        import random  # Add this at the top of h4tool.py if not already there

    def _recompute_overlays(self):
        """Generate overlaps based purely on neighbours, just like the game."""
        if True:
             return
        half = self.W // 2
        for ly in range(self.H):
            for lx in range(self.W):
                tile = self.grid[ly][lx]
                base = tile["terrain"]
                
                # The 4 quadrants: TL, TR, BL, BR
                dirs = [(-1, 0), (0, -1), (0, 1), (1, 0)]
                mask_digits = [0, 0, 0, 0]
                overlaps = []
                
                for i, (dx, dy) in enumerate(dirs):
                    nx, ny = lx + dx, ly + dy
                    if 0 <= nx < self.W and 0 <= ny < self.H:
                        nt = self.grid[ny][nx]["terrain"]
                        if nt != base:
                            mask_digits[i] = 1
                            # Generate a random sub value (0-19) for variation
                            sub = random.randint(0, 19)
                            overlaps.append((nt, i, sub))
                
                # The mCode is just the 4 digits concatenated (e.g., 1, 1, 1, 0 -> 1110)
                if any(mask_digits):
                    mcode = int("".join(str(d) for d in mask_digits))
                    # Attach the computed mcode to all overlaps in this tile
                    tile["overlaps"] = [(nt, mcode, sub) for (nt, _, sub) in overlaps]
                else:
                    tile["overlaps"] = []

    def _draw_tile_pil(self, lx, ly, tile):
        cx, cy = self.iso(lx, ly)
        
        # 1. Draw the base terrain
        base_name = core.TERRAIN_NAMES.get(tile["terrain"], "")
        lib = self.app.assets
        if not lib: return False
        base_key = lib.lookup(base_name)
        if not base_key: return False
        
        base_idx = self._pick_base_asset(base_key)
        base_img = self._get_pil_image(lib.get(base_key, base_idx))
        if not base_img: return False
        final_img = base_img.copy()
        
        # 2. Apply transitions (only if there are overlaps)
        for intr_terrain, packed_mcode, sub in tile["overlaps"]:
            intr_name = core.TERRAIN_NAMES.get(intr_terrain, "")
            intr_key = lib.lookup(intr_name)
            if not intr_key: continue
            
            # Get the full diamond texture for the intruder
            intr_idx = self._pick_base_asset(intr_key)
            tex = self._get_pil_image(lib.get(intr_key, intr_idx))
            if not tex: continue
            
            # Get the alpha bitmap from the .h4d file using the real map mcode
            def_name = self.def_var.get()
            if not self.app.transitions: continue
            
            mcode_dec = core.short_to_mcode(packed_mcode)
            entry = self.app.transitions.entries_by_mcode(def_name).get(mcode_dec)
            if entry is None: continue
            
            dtype = entry[0]
            payload = entry[1:]
            if dtype == 0x01:
                W, H = 16, 10
            elif dtype == 0x04:
                W, H = 32, 17
            else:
                continue
                
            # Build the 16x10 mask
            mask = Image.new("L", (W, H), 0)
            for i in range(min(len(payload), W*H)):
                x, y = i % W, i // W
                mask.putpixel((x, y), payload[i])
                
            # Scale up to 100x100
            mask = mask.resize((100, 100), Image.NEAREST)
            
            # Composite the intruder texture through the mask
            overlay = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
            overlay.paste(tex, (0, 0), mask)
            final_img = Image.alpha_composite(final_img, overlay)
            
        # 3. Draw to canvas
        zoom = self.zoom_var.get()
        if zoom > 1:
            final_img = final_img.resize((final_img.width * zoom, final_img.height * zoom), Image.NEAREST)
            
        tk_img = ImageTk.PhotoImage(final_img)
        self._images.append(tk_img)
        
        bbox = final_img.getbbox()
        if bbox:
            x0, y0, x1, y1 = bbox
            img_cx = (x0 + x1) / 2
            img_cy = (y0 + y1) / 2
            offset_x = cx + (50 * zoom - img_cx)
            offset_y = cy + (50 * zoom - img_cy)
        else:
            offset_x, offset_y = cx, cy
            
        self.canvas.create_image(offset_x, offset_y, image=tk_img, anchor="center")
        return True

    def _pick_base_asset(self, key):
        """Find the full-diamond asset."""
        lib = self.app.assets
        if not lib: return 22
        available = sorted(lib.keys.get(key, {}))
        if not available: return 22
        
        # First, try asset 22 (the documented default)
        if 22 in available:
            return 22
            
        # Otherwise, look for the largest by bounding box
        best_idx = available[0]
        max_area = 0
        for idx in available:
            path = lib.get(key, idx)
            if not path: continue
            img = self._get_pil_image(path)
            if not img: continue
            bbox = img.getbbox()
            if not bbox: continue
            w = bbox[2] - bbox[0]
            h = bbox[3] - bbox[1]
            area = w * h
            if area > max_area:
                max_area = area
                best_idx = idx
        return best_idx

    # -- drawing --------------------------------------------------------------
    def redraw(self):
        self.canvas.delete("all")
        self._images = []

        cells = sorted([(lx, ly) for lx in range(self.W) for ly in range(self.H)], key=lambda p: p[0] + p[1])

        for lx, ly in cells:
            cx, cy = self.iso(lx, ly)
            tile = self.grid[ly][lx]
            
            # Try PIL rendering
            if not self._draw_tile_pil(lx, ly, tile):
                # Fallback to flat color
                color = core.TERRAIN_COLORS.get(tile["terrain"], "#888")
                self.canvas.create_polygon(self.diamond(cx, cy), fill=color, outline="#333")

        # Draw hitboxes if requested
        if self.show_hitboxes.get():
            for ly in range(self.H):
                for lx in range(self.W):
                    cx, cy = self.iso(lx, ly)
                    self.canvas.create_polygon(self.diamond(cx, cy), fill="", outline="red", width=1)

        # Draw outline for real tiles
        for ly in range(self.H):
            for lx in range(self.W):
                if self.grid[ly][lx].get("real"):
                    cx, cy = self.iso(lx, ly)
                    self.canvas.create_polygon(self.diamond(cx, cy), fill="", outline="#e08020", width=1)

    def update_definitions(self):
        if self.app.transitions:
            names = self.app.transitions.names()
            self.def_combo.configure(values=names)
            if names and self.def_var.get() not in names:
                self.def_var.set(names[0])
                self.redraw()

    def open_sweep_dialog(self):
        if not self.app.map:
            messagebox.showinfo("No map", "Load a map first.")
            return
        SweepDialog(self, self.app)

# ================================================================ Console tab


class ConsoleTab(ttk.Frame):
    """
    REPL-style console.

    Multi-line input works via codeop.compile_command: incomplete statements
    keep the '...' prompt and buffer lines until the statement parses. Ctrl+Enter
    runs the buffer immediately. Tab inserts four spaces (instead of moving focus).

    Names bound into the namespace at construction:
        core, app, h4c, blob, map, transitions, assets   (refreshed by App)
        ts, tr                                            (shortcuts)
        md(name), mb(name, mcode), ra(name, mcode, wb=4)  (helpers)
        all_mcodes(), names(), tile(idx, lvl=0), at(r, c, lvl=0)
    """

    PROMPT = ">>> "
    CONT   = "... "
    INDENT = "    "

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._buffer = ""
        self._buf_lines = []
        self._cursor_indent = 0
        self._history = []
        self._hist_idx = 0
        self._live_buffer = ""
        self._live_indent = 0
        self._call_counter = 0

        self.text = scrolledtext.ScrolledText(
            self, font=("Consolas", 10), bg="#101010", fg="#ddd",
            insertbackground="white")
        self.text.pack(fill="both", expand=True, padx=4, pady=(4, 0))
        self.text.tag_config("prompt", foreground="#5faaff")
        self.text.tag_config("error",  foreground="#ff6666")
        self.text.tag_config("dim",    foreground="#888")
        self.text.tag_config("cont",   foreground="#888")

        self.entry = tk.Entry(self, font=("Consolas", 10),
                              bg="#101010", fg="#ddd",
                              insertbackground="white")
        self.entry.pack(fill="x", padx=4, pady=4)
        self.entry.bind("<Return>",      self.on_enter)
        self.entry.bind("<Control-Return>", self.on_ctrl_enter)
        self.entry.bind("<Up>",          self._hist_prev)
        self.entry.bind("<Down>",        self._hist_next)
        self.entry.bind("<Tab>",         self._insert_indent)
        self.entry.bind("<Escape>",      self._clear_buffer)

        self.ns = {"core": core, "app": app, "_": None, "_i": 0}
        self._bind_aliases()

        self._write(
            "Python console.  Multi-line input: end a line with ':' to open a block, "
            "leave an empty line to finish.  Ctrl+Enter runs the buffer immediately.\n",
            "dim")
        self._write("Type `vars` to list bound names, `aliases` to list shortcuts.\n", "dim")
        self._show_vars()
        self._write(self.PROMPT, "prompt")

    # -- helpers --------------------------------------------------------------

    def _bind_aliases(self):
        ns = self.ns
        ns["ts"]  = lambda: self.app.transitions
        ns["tr"]  = lambda: self.app.transitions.raw_json if self.app.transitions else None
        ns["md"]  = lambda name: self.app.transitions.definitions[name]["mcode_order"]
        ns["mb"]  = lambda name, mcode: (self.app.transitions.mask_bytes(name, mcode) or b"").hex()
        ns["ra"]  = lambda name, mcode, wb=4: print(self.app.transitions.render_ascii(name, mcode, width_bytes=wb))
        ns["all_mcodes"] = self._all_mcodes
        ns["names"] = lambda: self.app.transitions.names() if self.app.transitions else []
        ns["tile"] = self._tile
        ns["at"]   = self._at

    def _all_mcodes(self):
        t = self.app.transitions
        if not t:
            return []
        u = set()
        for d in t.definitions.values():
            u.update(d["mcode_order"])
        return sorted(u)

    def _tile(self, idx, lvl=0):
        if not self.app.map:
            return None
        return self.app.map.levels[lvl][idx]

    def _at(self, r, c, lvl=0):
        if not self.app.map:
            return None
        idx = core.rc_to_index(r, c, self.app.map.grid_size)
        if idx is None:
            return None
        return self.app.map.levels[lvl][idx]

    def _write(self, s, tag=None):
        self.text.insert("end", s, tag or ())
        self.text.see("end")

    def _show_vars(self):
        lines = []
        for name in ("h4c", "blob", "map", "transitions", "assets"):
            val = self.ns.get(name)
            typ = type(val).__name__ if val is not None else "None"
            extra = ""
            if name == "h4c" and val is not None:
                extra = f" ({len(val.blobs)} blob(s))"
            elif name == "map" and val is not None:
                extra = f" (grid={val.grid_size}, terrain@{val.terrain_start:#x})"
            elif name == "transitions" and val is not None:
                extra = f" ({len(val.definitions)} definitions)"
            elif name == "assets" and val is not None:
                extra = (f" ({len(val.keys)} keys, "
                         f"{sum(len(v) for v in val.keys.values())} imgs)")
            lines.append(f"  {name:<11} {typ}{extra}")
        self._write("\n".join(lines) + "\n", "dim")

    def _show_aliases(self):
        self._write(
            "  ts()                -> transitions\n"
            "  tr()                -> transitions.raw_json\n"
            "  md(name)            -> mcode_order for a definition\n"
            "  mb(name, mcode)     -> mask bytes hex\n"
            "  ra(name, mcode, wb) -> print render_ascii at width_bytes=wb\n"
            "  all_mcodes()        -> sorted union of all mCodes\n"
            "  names()             -> definition names\n"
            "  tile(idx, lvl=0)    -> raw tile dict\n"
            "  at(r, c, lvl=0)     -> raw tile dict by frame coords\n"
            "  _                   -> last non-None result\n"
            "  _i                  -> call counter\n", "dim")

    # -- prompt / buffer ------------------------------------------------------

    def _set_prompt(self):
        self.entry.delete(0, "end")
        self._write(self.PROMPT if not self._buf_lines else self.CONT,
                    "prompt" if not self._buf_lines else "cont")
        if self._cursor_indent:
            self.entry.insert(0, " " * self._cursor_indent)

    def _clear_buffer(self, _=None):
        self._buffer = ""
        self._buf_lines = []
        self._cursor_indent = 0
        self.entry.delete(0, "end")
        self._write("\n", "dim")
        self._write(self.PROMPT, "prompt")
        return "break"

    def _insert_indent(self, _):
        self.entry.insert("insert", self.INDENT)
        return "break"

    # -- execution ------------------------------------------------------------

    def _execute(self, source):
        if not source.strip():
            return
        self.ns["_i"] += 1
        buf = io.StringIO()
        result = None
        try:
            with contextlib.redirect_stdout(buf), \
                 contextlib.redirect_stderr(buf):
                try:
                    result = eval(source, self.ns)
                except SyntaxError:
                    exec(source, self.ns)
                except Exception:
                    # eval may raise SyntaxError for statements; exec will handle.
                    # If eval raised something else, re-raise for the report.
                    raise
            out = buf.getvalue()
            if out:
                self._write(out)
            if result is not None:
                self.ns["_"] = result
                print_result = repr(result)
                # don't echo None from function-call expressions is already
                # handled by the "if result is not None" check.
                self._write(print_result + "\n")
        except Exception as e:
            self._write(buf.getvalue())
            self._write(f"{type(e).__name__}: {e}\n", "error")

    def on_enter(self, _):
        line = self.entry.get()
        self.entry.delete(0, "end")

        # special single-word commands
        stripped = line.strip()
        if not self._buf_lines and stripped in ("vars", "aliases"):
            self._write(line + "\n")
            (self._show_vars if stripped == "vars" else self._show_aliases)()
            self._write(self.PROMPT, "prompt")
            return

        self._buf_lines.append(line)
        source = "\n".join(self._buf_lines)

        # codeop determines completeness
        try:
            code = codeop.compile_command(source, "<console>", "single")
        except (SyntaxError, OverflowError, ValueError) as e:
            self._write(line + "\n")
            self._write(f"{type(e).__name__}: {e}\n", "error")
            self._buffer = ""
            self._buf_lines = []
            self._cursor_indent = 0
            self._write(self.PROMPT, "prompt")
            return

        if code is None:
            # not complete yet — show continuation prompt, handle auto-indent
            self._write(line + "\n")
            self._history.append(line)
            if stripped.endswith(":"):
                prev_indent = len(line) - len(line.lstrip())
                self._cursor_indent = prev_indent + len(self.INDENT)
            elif stripped == "":
                # empty line: dedent one level, or run if already at 0
                if self._cursor_indent > 0:
                    self._cursor_indent = max(0, self._cursor_indent - len(self.INDENT))
                else:
                    self._execute(source)
                    self._buf_lines = []
                    self._cursor_indent = 0
                    self._write(self.PROMPT, "prompt")
                    return
            else:
                self._cursor_indent = len(line) - len(line.lstrip())
            self._write(self.CONT, "cont")
            if self._cursor_indent:
                self.entry.insert(0, " " * self._cursor_indent)
            return

        # complete — run it
        self._write(line + "\n")
        self._history.append(line)
        self._execute(source)
        self._buf_lines = []
        self._cursor_indent = 0
        self._write(self.PROMPT, "prompt")

    def on_ctrl_enter(self, _):
        if not self._buf_lines:
            return self.on_enter(_)
        source = "\n".join(self._buf_lines)
        self._write("\n")
        self._execute(source)
        self._buf_lines = []
        self._cursor_indent = 0
        self.entry.delete(0, "end")
        self._write(self.PROMPT, "prompt")
        return "break"

    # -- history --------------------------------------------------------------

    def _hist_prev(self, _):
        if not self._history:
            return "break"
        if self._hist_idx == len(self._history):
            self._live_buffer = self.entry.get()
            self._live_indent = self._cursor_indent
        self._hist_idx = max(0, self._hist_idx - 1)
        self.entry.delete(0, "end")
        self.entry.insert(0, self._history[self._hist_idx])
        return "break"

    def _hist_next(self, _):
        if not self._history:
            return "break"
        self._hist_idx = min(len(self._history), self._hist_idx + 1)
        self.entry.delete(0, "end")
        if self._hist_idx < len(self._history):
            self.entry.insert(0, self._history[self._hist_idx])
        else:
            self.entry.insert(0, self._live_buffer)
            self._cursor_indent = self._live_indent
        return "break"

    # -- public ---------------------------------------------------------------

    def refresh_namespace(self):
        self.ns["h4c"] = self.app.h4c
        self.ns["map"] = self.app.map
        self.ns["blob"] = self.app.blob
        self.ns["transitions"] = self.app.transitions
        self.ns["assets"] = self.app.assets


# ================================================================ App

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("H4 Map & Transition Explorer")
        self.geometry("1400x900")
        self.h4c = self.blob = self.map = self.transitions = self.assets = None

        mb = tk.Menu(self)
        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label="Open .h4c...",
                       command=lambda: self.tabs["File"].open_file())
        fm.add_command(label="Open transitions JSON...",
                       command=lambda: self.tabs["File"].open_transitions())
        fm.add_command(label="Open assets folder...",
                       command=lambda: self.tabs["File"].open_assets())
        fm.add_separator()
        fm.add_command(label="Quit", command=self.quit)
        mb.add_cascade(label="File", menu=fm)
        self.config(menu=mb)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.tabs = {}
        for name, cls in [("File", FileTab), ("Hex", HexTab),
                          ("Tiles", TileTab), ("Grid", GridTab),
                          ("Console", ConsoleTab)]:
            t = cls(self.nb, self)
            self.nb.add(t, text=name)
            self.tabs[name] = t

    def select_blob(self, idx):
        self.blob = self.h4c.blobs[idx]
        self.map = self.blob.map
        self.tabs["Hex"].refresh()
        if self.map:
            self.tabs["Tiles"].update_range()
        self.tabs["Console"].refresh_namespace()

    def on_h4c_loaded(self):
        if self.h4c.blobs:
            self.select_blob(0)
        self.tabs["Console"].refresh_namespace()

    def on_transitions_loaded(self):
        self.tabs["Grid"].update_definitions()
        self.tabs["Console"].refresh_namespace()

    def on_assets_loaded(self):
        self.tabs["Console"].refresh_namespace()
        self.tabs["Grid"].redraw()


def main():
    app = App()
    argv = sys.argv[1:]
    if argv:
        try:
            app.h4c = core.H4CFile(argv[0])
            app.tabs["File"].info.insert("end", app.h4c.summary() + "\n")
            for i, b in enumerate(app.h4c.blobs):
                tag = "OK" if b.map else "parse error"
                app.tabs["File"].blob_list.insert(
                    "end", f"[{i}] @0x{b.offset:06x}  {len(b.payload)}B  {tag}")
            app.on_h4c_loaded()
        except Exception as e:
            print(f"could not load {argv[0]}: {e}")
    if len(argv) > 1:
        try:
            app.transitions = core.TransitionFile(argv[1])
            app.on_transitions_loaded()
        except Exception as e:
            print(f"could not load {argv[1]}: {e}")
    if len(argv) > 2:
        try:
            app.assets = core.AssetLibrary(argv[2])
            app.on_assets_loaded()
            app.tabs["File"].info.insert(
                "end", f"\nAssets loaded:\n{app.assets.summary()}\n")
        except Exception as e:
            print(f"could not load assets {argv[2]}: {e}")
    app.mainloop()


if __name__ == "__main__":
    main()