#!/usr/bin/env python3
"""utils/tests/test_layer.py -- guard the presentation-import boundary (AGENTS.md L5).

L5 used to claim ``pasyans4.py`` was the only module importing ``tkinter``/``PIL``; that had
quietly stopped being true (``gui_dialogs``, ``backs``, ``compose`` and ``deck`` all import them),
and Phase 3c increment 3 plans to put ``build_ui()`` in ``pasyans/app.py``, which needs Tk too.
The rule was therefore relaxed to name the actual presentation shell instead of pretending to a
single importer. These checks pin the part of the old rule that still earns its keep:

* the headless core never touches ``tkinter``/``PIL``, at any nesting depth;
* ``AppController``'s methods stay free of Tk handles, so the pump step remains testable
  through injected sinks even after widget construction moves into the same module.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "pasyans"

#: Rendering/toolkit packages that belong to the presentation shell.
GUI_PACKAGES = {"tkinter", "PIL"}

#: Modules allowed to import them: the front-end package plus the controller that builds the UI.
PRESENTATION_MODULES = {
	"app.py",  # build_ui()/run() (Phase 3c increment 3); see L5
	"gui_dialogs.py",
	"backs.py",
	"compose.py",
	"deck.py",
	# Not a UI module, but the single Pillow seam those three cross: keeping the decode
	# policy here is what stops PIL reaching into the callers around them.
	"imageio.py",
}

#: Pure core: no toolkit import anywhere in the file, at any indentation.
CORE_MODULES = [
	"model.py",
	"events.py",
	"pump.py",
	"session_store.py",
	"errors.py",
	"config.py",
	"cli.py",
	"log.py",
	"resources.py",
]


def _imported_packages(path: Path) -> set[str]:
	"""Top-level package names imported by ``path``, including function-scoped imports."""
	tree = ast.parse(path.read_text(encoding="utf-8"))
	found: set[str] = set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Import):
			found.update(alias.name.split(".")[0] for alias in node.names)
		elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
			found.add(node.module.split(".")[0])
	return found


def test_core_modules_stay_toolkit_free():
	for name in CORE_MODULES:
		path = PKG / name
		assert path.exists(), f"core module {name} vanished -- update this list deliberately"
		blocked = _imported_packages(path) & GUI_PACKAGES
		assert not blocked, f"{name} must stay headless, but imports {sorted(blocked)}"


def test_backends_stay_toolkit_free():
	for path in sorted((PKG / "backends").glob("*.py")):
		if path.name == "__init__.py":
			continue
		blocked = _imported_packages(path) & GUI_PACKAGES
		assert not blocked, f"backend {path.name} must stay headless, but imports {sorted(blocked)}"


def test_only_presentation_modules_import_the_toolkit():
	strays = sorted(p.name for p in sorted(PKG.glob("*.py")) if p.name not in PRESENTATION_MODULES and (_imported_packages(p) & GUI_PACKAGES))
	assert not strays, f"new toolkit importer(s) {strays}; either keep them headless or justify adding to the allow-list"


def test_app_controller_logic_never_touches_tk():
	"""``AppController`` may share a module with widgets, but its own code must not use them.

	The point of the extraction is that ``step()``/``reconcile_remote()`` can be driven from a
	unit test with stubbed sinks. If a method ever reaches for a Tk handle directly, that test
	could only pass against a real display -- so fail here instead. Names are derived from the
	module's own toolkit imports, which means this check is dormant until ``build_ui()`` actually
	brings Tk into the file, and strict from that moment on.
	"""
	src = (PKG / "app.py").read_text(encoding="utf-8")
	tree = ast.parse(src)
	tk_aliases = {
		(alias.asname or alias.name.split(".")[0])
		for node in ast.walk(tree)
		if isinstance(node, ast.Import)
		for alias in node.names
		if alias.name.split(".")[0] in GUI_PACKAGES
	}
	tk_aliases |= {"tkinter", "tk", "Tk", "Toplevel", "Canvas"}

	controller = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "AppController"), None)
	assert controller is not None, "AppController missing from pasyans/app.py"

	for method in [n for n in controller.body if isinstance(n, ast.FunctionDef)]:
		for node in ast.walk(method):
			if isinstance(node, ast.Call):
				fn = node.func
				root = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else getattr(fn, "id", "")
				assert root not in tk_aliases, (
					f"AppController.{method.name} constructs/instantiates {root!r}; keep rendering "
					f"behind the injected click_sink/reset_sink/repaint_fn so the pump stays testable"
				)
			if isinstance(node, ast.Name) and node.id in tk_aliases and isinstance(node.ctx, ast.Load):
				raise AssertionError(f"AppController.{method.name} references toolkit name {node.id!r}; keep rendering behind the injected sinks so the pump stays testable")
