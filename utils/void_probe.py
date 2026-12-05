#!/usr/bin/env python3
"""Live-grid image probe: which picture does each card cell actually display?

Boots the real app with mainloop stubbed (same trick as utils/ui_snapshot.py), walks the card grid, and classifies
each cell's Tk photo by its centre pixel against the bundled rain frame and the
three default backs.  Run: ``python3 utils/void_probe.py``
"""

import json
import sys
import tkinter as tk

sys.path.insert(0, "/Users/woody_old/Desktop/CurrentDevProjects/PyPasyans")

from PIL import Image

import pasyans4
from pasyans.backs import default_back_paths, default_void_image_path

VOIDS = {(0, 0), (1, 0), (2, 1)}


_cache: dict = {}


def _centre(path, size):
	key = (str(path), size)
	if key not in _cache:
		with Image.open(path) as im:
			im.seek(0)
			rgb = im.convert("RGB").resize(size)
			_cache[key] = rgb.getpixel((size[0] // 2, size[1] // 2))
	return _cache[key]


def ref_colors(size):
	refs = {"rain": _centre(default_void_image_path(), size)}
	for path in default_back_paths():
		refs["back:" + path.name] = _centre(path, size)
	return refs


def main() -> int:
	real_mainloop = tk.Tk.mainloop
	roots = []

	def fake(self, n=0):
		self.update_idletasks()
		roots.append(self)

	tk.Tk.mainloop = fake  # type: ignore[method-assign]
	sys.argv = ["pasyans4", "--seed", "7", "--void", json.dumps([[x, y] for x, y in sorted(VOIDS)])]
	pasyans4.main()
	tk.Tk.mainloop = real_mainloop  # type: ignore[method-assign]
	root = roots[0]

	def walk(widget):
		out = list(widget.winfo_children())
		for child in widget.winfo_children():
			out.extend(walk(child))
		return out

	buttons = [w for w in walk(root) if w.winfo_class() == "Button" and str(w.grid_info().get("row", "")).isdigit()]
	rain_cells, bad = set(), []
	for btn in buttons:
		name = btn.cget("image")
		if not name:
			continue
		x, y = int(btn.grid_info()["column"]), int(btn.grid_info()["row"])
		w, h = int(root.tk.call("image", "width", name)), int(root.tk.call("image", "height", name))
		refs = ref_colors((w, h))
		c, m, s = root.tk.call(name, "get", w // 2, h // 2)
		got = (int(c), int(m), int(s))
		best = min(refs, key=lambda k: sum(abs(a - b) for a, b in zip(got, refs[k], strict=True)))
		if best == "rain":
			rain_cells.add((x, y))
		if ((x, y) in VOIDS) != (best == "rain"):
			bad.append(((x, y), best, got))
	print(f"grid buttons: {len(buttons)}, showing rain: {sorted(rain_cells)}")
	print(f"void cells asked for: {sorted(VOIDS)}")
	for cell, kind, px in bad[:8]:
		print(f"  MISMATCH cell {cell} looks like {kind} pixel={px}")
	ok = rain_cells == VOIDS
	print("VERDICT:", "void slots show the rain image" if ok else "MISMATCH")
	return 0 if ok else 1


if __name__ == "__main__":
	sys.exit(main())
