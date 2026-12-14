"""AST guard: no board callback may read the legacy module globals.

The Tk Tail refactor (docs/PLAN-modular-event-loop-refactor.md section 14.3) hands
board state through :class:`pasyans.app.GuiState` instead of module globals.  The
names below are being deleted one cluster at a time; every entry whose migration
has landed joins ``MIGRATED`` so a stray bare reference fails here rather than at
runtime behind a GUI click.  ``run()`` is exempt: it owns the bootstrap that
populates the state object, and its locals shadow the module names.
"""

import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

#: Names fully migrated to ``GuiState`` -- nothing outside ``run()`` may mention them.
MIGRATED = {
	"GRID_COLS",
	"GRID_ROWS",
	"_app",
	"_bridge",
	"_debug_text",
	"_face_worker",
	"_faces",
	"_loading_overlay",
	"_pairing_store",
	"_seed_var",
	"_status_bar",
	"_status_msg",
	"_waiting_faces",
	"_web_server",
	"card_defs",
	"card_list",
	"card_size",
	"compositor",
	"frm",
	"highlighted",
	"mat_border",
	"model",
	"mystic_seed",
	"nat_border",
	"pimages",
	"root",
	"seed_var",
	"slot_images",
	"void_cells",
}


def _offenders() -> list[str]:
	tree = ast.parse((ROOT / "pasyans4.py").read_text())
	bad: list[str] = []
	for node in tree.body:
		if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			continue
		if node.name == "run":
			continue
		shadowed = {a.arg for a in node.args.args}
		for sub in ast.walk(node):
			if isinstance(sub, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
				targets = sub.targets if isinstance(sub, ast.Assign) else [sub.target]
				for t in targets:
					if isinstance(t, ast.Name):
						shadowed.add(t.id)
			if isinstance(sub, ast.Name) and sub.id in MIGRATED - shadowed:
				bad.append(f"{node.name}:{sub.lineno}:{sub.id}")
	return bad


def test_migrated_names_are_never_read_outside_run() -> None:
	assert _offenders() == []


@pytest.mark.parametrize("name", sorted(MIGRATED))
def test_migrated_name_has_no_module_declaration_left(name: str) -> None:
	"""The deletion is permanent: a re-added module-level binding fails here."""
	tree = ast.parse((ROOT / "pasyans4.py").read_text())
	declared = any(
		isinstance(n, (ast.Assign, ast.AnnAssign)) and any(isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))
		for n in tree.body
	)
	assert not declared, f"{name} is back as a module global"
