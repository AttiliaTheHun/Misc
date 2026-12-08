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
from tkinter import ttk, filedialog, messagebox, scrolledtext
import codeop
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
        ttk.Button(row1, text="Find mCode...",
                   command=self.find_mcode).pack(side="left", padx=4)

        row2 = ttk.Frame(self); row2.pack(fill="x", padx=4, pady=(4, 0))
        ttk.Label(row2, text="Frame (r,c):").pack(side="left")
        self.row_var = tk.IntVar(value=1)
        row_spin = ttk.Spinbox(row2, from_=1, to=999, width=4,
                               textvariable=self.row_var,
                               command=self.find_by_rc)
        row_spin.pack(side="left")
        row_spin.bind("<Return>", lambda e: self.find_by_rc())
        ttk.Label(row2, text=",").pack(side="left")
        self.col_var = tk.IntVar(value=38)
        col_spin = ttk.Spinbox(row2, from_=1, to=999, width=4,
                               textvariable=self.col_var,
                               command=self.find_by_rc)
        col_spin.pack(side="left")
        col_spin.bind("<Return>", lambda e: self.find_by_rc())
        ttk.Button(row2, text="Go to rc",
                   command=self.find_by_rc).pack(side="left", padx=4)

        ttk.Label(row2, text="| Screen (u,v):").pack(side="left", padx=(12, 0))
        self.u_var = tk.IntVar(value=37)
        u_spin = ttk.Spinbox(row2, from_=-999, to=999, width=4,
                             textvariable=self.u_var, command=self.find_by_uv)
        u_spin.pack(side="left")
        u_spin.bind("<Return>", lambda e: self.find_by_uv())
        ttk.Label(row2, text=",").pack(side="left")
        self.v_var = tk.IntVar(value=39)
        v_spin = ttk.Spinbox(row2, from_=-999, to=999, width=4,
                             textvariable=self.v_var, command=self.find_by_uv)
        v_spin.pack(side="left")
        v_spin.bind("<Return>", lambda e: self.find_by_uv())
        ttk.Button(row2, text="Go to uv",
                   command=self.find_by_uv).pack(side="left", padx=4)

        self.text = scrolledtext.ScrolledText(self, font=("Consolas", 10))
        self.text.pack(fill="both", expand=True, padx=4, pady=4)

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
        rc = core.tile_rc(idx, self.app.map.grid_size)
        self._set(self.app.map.describe_tile(lvl, idx))
        if rc:
            self.row_var.set(rc[0]); self.col_var.set(rc[1])
            u, v = core.tile_uv(rc[0], rc[1])
            self.u_var.set(u); self.v_var.set(v)

    def find_by_rc(self):
        if self.app.map is None: return
        row, col = self.row_var.get(), self.col_var.get()
        idx = core.rc_to_index(row, col, self.app.map.grid_size)
        if idx is None:
            self._set(f"No valid tile at frame ({row}, {col})"); return
        if not (0 <= idx < self.app.map.num_tiles):
            self._set(f"Index {idx} out of range"); return
        self.idx_var.set(idx)
        self.show()

    def find_by_uv(self):
        if self.app.map is None: return
        u, v = self.u_var.get(), self.v_var.get()
        rc = core.uv_to_rc(u, v)
        if rc is None:
            self._set(f"No tile at screen ({u}, {v}) "
                      f"(u+v must be even)"); return
        self.row_var.set(rc[0]); self.col_var.set(rc[1])
        self.find_by_rc()

    def _set(self, s):
        self.text.delete("1.0", "end")
        self.text.insert("end", s)

    def find_mcode(self):
        if self.app.map is None: return
        dlg = tk.Toplevel(self); dlg.title("Find mCode")
        ttk.Label(dlg, text="mCode (base-4 digits, e.g. 1003):").grid(
            row=0, column=0, padx=6, pady=6)
        ent = ttk.Entry(dlg); ent.grid(row=0, column=1, padx=6, pady=6)
        out = scrolledtext.ScrolledText(dlg, height=20, width=80,
                                        font=("Consolas", 10))
        out.grid(row=2, column=0, columnspan=2, padx=6, pady=6)
        def go():
            try: m = core.mcode_to_short(int(ent.get()))
            except Exception as e:
                out.insert("end", f"bad mcode: {e}\n"); return
            out.delete("1.0", "end")
            found = 0
            for lvl, tiles in enumerate(self.app.map.levels):
                for t in tiles:
                    for tc, mc, sb in t["terrain_intersections"]:
                        if mc == m:
                            rc = core.tile_rc(t["index"],
                                             self.app.map.grid_size)
                            out.insert("end",
                                f"L{lvl} idx={t['index']} "
                                f"rc={rc}  base=0x{t['terrain']:04x}  "
                                f"intr=0x{tc:04x}  sub=0x{sb:02x}\n")
                            found += 1
            out.insert("end", f"\n{found} matches.\n")
        ent.bind("<Return>", lambda e: go())
        ttk.Button(dlg, text="Search", command=go).grid(
            row=1, column=0, columnspan=2, pady=4)


# ================================================================ Grid tab

class GridTab(ttk.Frame):
    """
    9x9 window of the map (or a synthetic 9x9 grid if no map is loaded),
    centred on (r, c). Real map data is loaded for the window; left-click
    cycles a tile's base terrain forward, right-click backward. Overlays
    are recomputed live from neighbours, using the current transition path.
    """
    PALETTE = [0x0101, 0x0001, 0x0006, 0x0106, 0x0000, 0x0100,
               0x0002, 0x0005, 0x0007, 0x0010]
    QUAD_INFO = [(-1, 0, "TL", 111), (0, -1, "TR", 212),
                 (0, 1, "BL", 133), (1, 0, "BR", 1003)]

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app

        # 9x9 grid of local tile dicts: {"terrain": int, "overlaps": [(intr, mcode, sub)], "real": bool}
        # Initially synthetic (all grass). Replaced by real map data on load / recentre.
        self.center = (1, 38)         # (r, c) at the centre of the window
        self.W = self.H = 9
        self.hw, self.hh = 30, 17
        self.origin = (500, 200)
        self.zoom_var = tk.IntVar(value=2)
        self._images = []
        self._img_cache = {}
        self.grid = self._blank_grid()

        self._build_controls()
        self._build_canvas()
        self.after(150, self.redraw)

    # -- model ----------------------------------------------------------------

    def _blank_grid(self):
        return [[{"terrain": 0x0101, "overlaps": [], "real": False}
                 for _ in range(self.W)] for _ in range(self.H)]

    def load_from_map(self, centre):
        """Populate the 9x9 grid from real map data around (r, c)."""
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

    def _recompute_overlays(self):
        """Recompute intruding overlaps from neighbour terrains (local override)."""
        half = self.W // 2
        for ly in range(self.H):
            for lx in range(self.W):
                tile = self.grid[ly][lx]
                base = tile["terrain"]
                overlaps = []
                for dx, dy, quad, mcode in self.QUAD_INFO:
                    nx, ny = lx + dx, ly + dy
                    if 0 <= nx < self.W and 0 <= ny < self.H:
                        nt = self.grid[ny][nx]["terrain"]
                        if nt != base:
                            overlaps.append((nt, mcode, self.sub_byte_var.get()))
                tile["overlaps"] = overlaps

    # -- controls -------------------------------------------------------------

    def _build_controls(self):
        row1 = ttk.Frame(self); row1.pack(fill="x", padx=4, pady=(4, 0))

        ttk.Label(row1, text="Centre (r,c):").pack(side="left")
        self.crow_var = tk.IntVar(value=self.center[0])
        cr_spin = ttk.Spinbox(row1, from_=1, to=999, width=4,
                              textvariable=self.crow_var,
                              command=self.recenter)
        cr_spin.pack(side="left")
        cr_spin.bind("<Return>", lambda e: self.recenter())
        ttk.Label(row1, text=",").pack(side="left")
        self.ccol_var = tk.IntVar(value=self.center[1])
        cc_spin = ttk.Spinbox(row1, from_=1, to=999, width=4,
                              textvariable=self.ccol_var,
                              command=self.recenter)
        cc_spin.pack(side="left")
        cc_spin.bind("<Return>", lambda e: self.recenter())
        ttk.Button(row1, text="Recentre",
                   command=self.recenter).pack(side="left", padx=4)

        ttk.Label(row1, text="Transition path:").pack(side="left", padx=(12, 0))
        self.def_var = tk.StringVar(value="land1")
        self.def_combo = ttk.Combobox(row1, textvariable=self.def_var,
                                      state="readonly", width=16,
                                      values=["land1"])
        self.def_combo.pack(side="left", padx=4)
        self.def_combo.bind("<<ComboboxSelected>>",
                            lambda e: self.redraw())

        ttk.Label(row1, text="Base asset idx:").pack(side="left", padx=(12, 0))
        self.base_asset_var = tk.IntVar(value=56)
        b = ttk.Spinbox(row1, from_=0, to=99, width=4,
                        textvariable=self.base_asset_var, command=self.redraw)
        b.pack(side="left"); b.bind("<Return>", lambda e: self.redraw())

        row2 = ttk.Frame(self); row2.pack(fill="x", padx=4, pady=(4, 4))

        ttk.Label(row2, text="Overlay idx source:").pack(side="left")
        self.overlay_src_var = tk.StringVar(value="sub byte")
        ov = ttk.Combobox(row2, textvariable=self.overlay_src_var,
                          state="readonly", width=12,
                          values=["sub byte", "mcode order", "manual"])
        ov.pack(side="left", padx=4)
        ov.bind("<<ComboboxSelected>>", lambda e: self.redraw())

        ttk.Label(row2, text="Sub byte:").pack(side="left", padx=(12, 0))
        self.sub_byte_var = tk.IntVar(value=1)
        s = ttk.Spinbox(row2, from_=0, to=4, width=3,
                        textvariable=self.sub_byte_var,
                        command=lambda: (self._recompute_overlays(),
                                         self.redraw()))
        s.pack(side="left")
        s.bind("<Return>",
               lambda e: (self._recompute_overlays(), self.redraw()))

        ttk.Label(row2, text="Manual idx:").pack(side="left", padx=(12, 0))
        self.overlay_manual_var = tk.IntVar(value=0)
        m = ttk.Spinbox(row2, from_=0, to=99, width=4,
                        textvariable=self.overlay_manual_var,
                        command=self.redraw)
        m.pack(side="left"); m.bind("<Return>", lambda e: self.redraw())

        ttk.Label(row2, text="| Zoom:").pack(side="left", padx=(12, 0))
        z = ttk.Spinbox(row2, from_=1, to=8, width=3,
                        textvariable=self.zoom_var, command=self.redraw)
        z.pack(side="left"); z.bind("<Return>", lambda e: self.redraw())

        ttk.Button(row2, text="Show mask interpretations...",
                   command=self.show_interpretations).pack(side="left",
                                                           padx=(12, 0))

        ttk.Label(self, text="Left-click: next terrain.  Right-click: previous. "
                             "Orange outline = real tile from the map.",
                  foreground="#666").pack(anchor="w", padx=6)

    def _build_canvas(self):
        self.canvas = tk.Canvas(self, bg="#1a1a1a")
        self.canvas.pack(fill="both", expand=True, padx=4, pady=4)
        self.canvas.bind("<Button-1>", lambda e: self.on_click(e, +1))
        self.canvas.bind("<Button-3>", lambda e: self.on_click(e, -1))
        self.canvas.bind("<Configure>", lambda e: self._recenter())

    # -- geometry -------------------------------------------------------------

    @property
    def HW(self): return self.hw * self.zoom_var.get()
    @property
    def HH(self): return self.hh * self.zoom_var.get()

    def iso(self, lx, ly):
        """Local grid coords -> screen. (lx, ly) are window-relative."""
        ox, oy = self.origin
        return ox + (lx - ly) * self.HW, oy + (lx + ly) * self.HH

    def diamond(self, cx, cy):
        return [(cx, cy - self.HH), (cx + self.HW, cy),
                (cx, cy + self.HH), (cx - self.HW, cy)]

    def inside(self, px, py, cx, cy):
        return abs(px - cx) / self.HW + abs(py - cy) / self.HH <= 1.0

    def _recenter(self):
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 50 or h < 50: return
        # 9 tiles across in local coords: max extent = (4+4)*HW wide, (4+4)*HH tall
        self.origin = (w // 2, h // 2 - 4 * self.HH)
        self.redraw()

    def recenter(self):
        rc = (self.crow_var.get(), self.ccol_var.get())
        self.load_from_map(rc)
        self._recompute_overlays()
        self.redraw()

    # -- interaction ----------------------------------------------------------

    def on_click(self, e, delta):
        for ly in range(self.H):
            for lx in range(self.W):
                cx, cy = self.iso(lx, ly)
                if self.inside(e.x, e.y, cx, cy):
                    cur = self.grid[ly][lx]["terrain"]
                    try: i = self.PALETTE.index(cur)
                    except ValueError: i = 0
                    self.grid[ly][lx]["terrain"] = self.PALETTE[
                        (i + delta) % len(self.PALETTE)]
                    self._recompute_overlays()
                    self.redraw()
                    return

    # -- assets ---------------------------------------------------------------

    def _get_photo(self, path, zoom):
        key = (path, zoom)
        if key in self._img_cache: return self._img_cache[key]
        try:
            img = tk.PhotoImage(file=path)
            if zoom > 1: img = img.zoom(zoom)
        except Exception:
            return None
        self._img_cache[key] = img
        return img

    def _draw_asset(self, cx, cy, terrain_name, asset_idx):
        lib = self.app.assets
        if not lib: return False
        key = lib.lookup(terrain_name)
        if not key: return False
        path = lib.get(key, asset_idx)
        if not path: return False
        photo = self._get_photo(path, self.zoom_var.get())
        if not photo: return False
        self.canvas.create_image(cx, cy, image=photo, anchor="center")
        self._images.append(photo)
        return True

    def _pick_asset_index(self, mcode, sub):
        src = self.overlay_src_var.get()
        if src == "sub byte": return sub
        if src == "manual": return self.overlay_manual_var.get()
        if src == "mcode order":
            if not self.app.transitions: return sub
            order = self.app.transitions.definitions.get(
                self.def_var.get(), {}).get("mcode_order", [])
            try: return order.index(mcode)
            except ValueError: return sub
        return 0

    # -- drawing --------------------------------------------------------------

    def redraw(self):
        self.canvas.delete("all")
        self._images = []

        cells = sorted(
            [(lx, ly) for lx in range(self.W) for ly in range(self.H)],
            key=lambda p: p[0] + p[1])

        for lx, ly in cells:
            cx, cy = self.iso(lx, ly)
            tile = self.grid[ly][lx]
            base = tile["terrain"]
            base_name = core.TERRAIN_NAMES.get(base, "")

            if not self._draw_asset(cx, cy, base_name,
                                    self.base_asset_var.get()):
                color = core.TERRAIN_COLORS.get(base, "#888")
                self.canvas.create_polygon(self.diamond(cx, cy),
                                           fill=color, outline="#333")

            for intr, mcode, sub in tile["overlaps"]:
                nname = core.TERRAIN_NAMES.get(intr, "")
                asset_idx = self._pick_asset_index(mcode, sub)
                if not self._draw_asset(cx, cy, nname, asset_idx):
                    # fallback: tinted diamond
                    color = core.TERRAIN_COLORS.get(intr, "#888")
                    self.canvas.create_polygon(self.diamond(cx, cy),
                                               fill=color, outline="",
                                               stipple="gray25")

            # real-tile outline
            if tile.get("real"):
                self.canvas.create_polygon(self.diamond(cx, cy),
                                           fill="", outline="#e08020",
                                           width=1)

        # centre marker + index labels
        for ly in range(self.H):
            for lx in range(self.W):
                cx, cy = self.iso(lx, ly)
                tile = self.grid[ly][lx]
                if tile.get("index") is not None:
                    self.canvas.create_text(
                        cx, cy + self.HH - 6, text=f"{tile['index']}",
                        fill="white", font=("Consolas", max(7, 8 * self.zoom_var.get() // 2)))
        ccx, ccy = self.iso(self.W // 2, self.H // 2)
        self.canvas.create_polygon(self.diamond(ccx, ccy),
                                   fill="", outline="#ffcc00", width=2)
        self.canvas.create_text(20, 20, anchor="nw",
            text=f"window centre: r{self.center[0]} c{self.center[1]}  "
                 f"({self.W}x{self.H} tiles)",
            fill="#aaa", font=("Consolas", 10))

    def update_definitions(self):
        if self.app.transitions:
            names = self.app.transitions.names()
            self.def_combo.configure(values=names)
            if names and self.def_var.get() not in names:
                self.def_var.set(names[0])

    # -- interpretations dialog ----------------------------------------------

    def show_interpretations(self):
        if not self.app.transitions:
            messagebox.showinfo("No transitions",
                                "Load transitions JSON first."); return
        dlg = tk.Toplevel(self)
        dlg.title("mEntryDefinition interpretations")
        dlg.geometry("1000x760")

        ctrl = ttk.Frame(dlg); ctrl.pack(fill="x", padx=4, pady=4)
        ttk.Label(ctrl, text="Definition:").pack(side="left")
        def_var = tk.StringVar(value=self.def_var.get())
        def_cb = ttk.Combobox(ctrl, textvariable=def_var, state="readonly",
                              values=self.app.transitions.names(), width=16)
        def_cb.pack(side="left", padx=4)

        ttk.Label(ctrl, text="mCode:").pack(side="left", padx=(12, 0))
        mcode_var = tk.IntVar(value=111)
        mcode_entry = ttk.Entry(ctrl, width=8, textvariable=mcode_var)
        mcode_entry.pack(side="left")

        ttk.Label(ctrl, text="(TL=111 TR=212 BL=133 BR=1003)",
                  foreground="#666").pack(side="left", padx=(12, 0))
        for txt, val in [("TL", 111), ("TR", 212), ("BL", 133), ("BR", 1003)]:
            ttk.Button(ctrl, text=txt,
                       command=lambda v=val: mcode_var.set(v)
                       ).pack(side="left", padx=2)

        text = scrolledtext.ScrolledText(dlg, font=("Consolas", 10))
        text.pack(fill="both", expand=True, padx=4, pady=4)

        def render_all(*_):
            text.delete("1.0", "end")
            try: mcode = int(mcode_var.get())
            except Exception:
                text.insert("end", "bad mCode\n"); return
            name = def_var.get()
            data = self.app.transitions.mask_bytes(name, mcode)
            if data is None:
                text.insert("end", f"No entry for mCode {mcode} in {name}\n")
                return
            text.insert("end", f"mCode={mcode}  def={name}  "
                               f"len={len(data)} bytes\n\n")
            text.insert("end", "Raw bytes:\n  " + data.hex() + "\n\n")
            for wb in (1, 2, 4, 8, 16):
                if len(data) % wb: continue
                text.insert("end", f"--- {wb} byte(s)/row ---\n")
                text.insert("end",
                    self.app.transitions.render_ascii(
                        name, mcode, width_bytes=wb) + "\n\n")
            text.insert("end", "--- as integers (16/row) ---\n")
            e = self.app.transitions.entries_by_mcode(name).get(mcode, [])
            for i in range(0, len(e), 16):
                text.insert("end", f"  [{i:3d}] " + " ".join(
                    f"{v:4d}" for v in e[i:i+16]) + "\n")

        def_var.trace_add("write", render_all)
        mcode_var.trace_add("write", render_all)
        ttk.Button(ctrl, text="Render",
                   command=render_all).pack(side="left", padx=4)
        render_all()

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