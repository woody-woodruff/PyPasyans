#!/usr/bin/env python3
"""Widget-tree snapshot, for proving a UI refactor moved nothing.

Phase 3c moves widget construction out of ``pasyans4.main()`` into
:mod:`pasyans.app`.  Those widgets have no tests (they need a display), so the
gate is behavioural: boot the real app, stop at ``mainloop``, walk the Tk tree
and describe every widget — position, size and the properties that show.  Diff
two snapshots and a layout change cannot hide.

Usage::

	python3 utils/ui_snapshot.py OUT.json [--seed 1234] [any pasyans4 flag...]

Any unrecognised flag is passed straight through to the app, so a snapshot can
be taken under whatever configuration matters (``--debug`` adds the debug
panel).  Pass ``--seed``: card faces come from the deal, and two runs of the
same seed must produce identical trees.

Exit status: 0 on success, 2 if the app could not start (no display, bad args).
"""

from __future__ import annotations

import json
import sys

#: Widget options worth recording.  Anything absent from a widget is skipped
#: rather than recorded as ``None``, so the JSON stays small enough to read.
PROPS = (
	"text",
	"width",
	"height",
	"bg",
	"background",
	"fg",
	"foreground",
	"font",
	"relief",
	"bd",
	"padx",
	"pady",
	"ipadx",
	"ipady",
	"state",
	"anchor",
	"justify",
	"wraplength",
	"highlightthickness",
)


def _describe(widget) -> dict:
	"""One widget as plain data: class, geometry, visible options."""
	entry = {"path": None, "class": type(widget).__name__, "tk_class": widget.winfo_class()}
	try:
		entry["geom"] = [widget.winfo_x(), widget.winfo_y(), widget.winfo_width(), widget.winfo_height()]
	except Exception as exc:  # noqa: BLE001  # pragma: no cover - defensive: an unrealised widget
		entry["geom"] = f"<{type(exc).__name__}>"
	for prop in PROPS:
		try:
			value = widget.cget(prop)
		except Exception:  # noqa: BLE001 - probe-style read: absent options simply do not apply  # noqa: BLE001 - a widget that lacks an option is not an error
			continue
		if value in ("", None, 0, "none"):
			continue
		text = str(value)
		# Fonts render as a tuple whose repr embeds a Tcl object id; keep the shape.
		entry[prop] = text.split(" ")[0] if prop == "font" and "(" in text else text[:80]
	# An image option holds an object whose repr carries its address — record only
	# that one is attached, which is what a layout regression would change.
	for prop in ("image", "selectimage"):
		try:
			if widget.cget(prop):
				entry[prop] = True
		except Exception:  # noqa: BLE001 - probe-style read: absent options simply do not apply  # noqa: BLE001 - a widget that lacks an option is not an error
			pass
	return entry


def _walk(widget, path, out) -> None:
	for index, child in enumerate(widget.winfo_children()):
		child_path = f"{path}.{type(child).__name__}[{index}]"
		entry = _describe(child)
		entry["path"] = child_path
		out.append(entry)
		_walk(child, child_path, out)


def snapshot(root) -> list[dict]:
	"""Every descendant of *root*, in creation order, as JSON-ready dicts."""
	root.update_idletasks()
	root.update()
	out: list[dict] = []
	_walk(root, "root", out)
	return out


def main(argv) -> int:
	import tkinter as tk

	out_path = argv[0]
	app_args = argv[1:]

	def fake_mainloop(self, n=0):
		widgets = snapshot(self)
		with open(out_path, "w", encoding="utf-8") as handle:
			json.dump(widgets, handle, indent=1, sort_keys=True)
		print(f"[snapshot] {len(widgets)} widgets -> {out_path}", file=sys.stderr)

	tk.Tk.mainloop = fake_mainloop  # type: ignore[method-assign]  # stand-in: main() hands control back after one paint

	sys.path.insert(0, ".")
	sys.argv = ["pasyans4.py", *app_args]
	try:
		import pasyans4
	except Exception as exc:  # noqa: BLE001  # pragma: no cover - needs a broken environment
		print(f"[snapshot] cannot import pasyans4: {exc}", file=sys.stderr)
		return 2
	try:
		pasyans4.main()
	except Exception as exc:  # noqa: BLE001  # pragma: no cover - surfaces app-startup failures
		print(f"[snapshot] app failed to start: {exc}", file=sys.stderr)
		return 2
	return 0


if __name__ == "__main__":
	raise SystemExit(main(sys.argv[1:]))
