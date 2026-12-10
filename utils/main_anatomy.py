#!/usr/bin/env python3
"""Anatomy of the pasyans4 entry body -- the measurements the tail extraction depends on.

    python3 utils/main_anatomy.py                       # globals + seams
    python3 utils/main_anatomy.py globals               # who must stay in the `global` statement
    python3 utils/main_anatomy.py seams                 # candidate cut points and their crossing cost
    python3 utils/main_anatomy.py exec --data=A --data=B  # statements those runs executed in the entry body

``exec`` reads coverage data files, so collect them first: ``make cov`` for the unit layer, one
instrumented launch for the GUI layer. utils/main_coverage_probe.sh does both and prints exactly
the figures PLAN section 14 quotes; pass its output files as several ``--data`` arguments to see
their union.


Why each number needs a specific method (all three gotchas bit during the v0.10.0 review):

* Whether a name must stay in ``main()``'s ``global`` statement depends on whether *other*
  scopes resolve it at module level. Counting ``ast.Name`` nodes elsewhere counts unrelated
  locals that happen to share a name; ``symtable`` answers the question directly.
* Dynamic access (``globals().get("compositor")``) is invisible to any name scan, so it is
  swept separately -- dropping such a name silently breaks a runtime lookup.
* Line counts mislead about effort; statement counts and crossing costs do not.
"""

from __future__ import annotations

import ast
import json
import subprocess
import symtable
import sys
from collections.abc import Callable
from pathlib import Path

TARGET = "pasyans4.py"

#: Function names that have held the entry-point body, most recent first.
ENTRY_NAMES = ("run", "main")


def _module() -> tuple[str, ast.Module, ast.FunctionDef]:
	"""Return (source, tree, entry-body node).

	The body under study is ``run(args)`` since ``d360657``; before that it was ``main()``.
	Whichever candidate carries more statements wins, so the thin argv shim is never measured
	in place of the body it delegates to.
	"""
	src = Path(TARGET).read_text(encoding="utf-8")
	tree = ast.parse(src)
	cands = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ENTRY_NAMES]
	if not cands:
		raise SystemExit(f"no {'/'.join(ENTRY_NAMES)}() found in {TARGET}")
	main = max(cands, key=lambda n: sum(1 for _ in ast.walk(n)))
	return src, tree, main


def _declared(main: ast.FunctionDef) -> list[str]:
	seen: list[str] = []
	for stmt in main.body:
		if isinstance(stmt, ast.Global):
			seen.extend(a for a in stmt.names if a not in seen)
	return seen


def _dynamic_keys(tree: ast.Module) -> set[str]:
	"""String keys used against globals()/locals()/vars() anywhere in the module."""
	found: set[str] = set()
	for node in ast.walk(tree):
		if not isinstance(node, ast.Call):
			continue
		base = node.func.value if isinstance(node.func, ast.Attribute) else node.func
		if isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and base.func.id in ("globals", "locals", "vars"):
			for arg in node.args + [kw.value for kw in node.keywords]:
				found |= {s.value for s in ast.walk(arg) if isinstance(s, ast.Constant) and isinstance(s.value, str)}
	return found


def cmd_globals() -> None:
	src, tree, main = _module()
	declared = _declared(main)
	dyn = _dynamic_keys(tree)

	root = symtable.symtable(src, TARGET, "exec")

	def scopes(scope: symtable.SymbolTable) -> list[symtable.SymbolTable]:
		out: list[symtable.SymbolTable] = []
		for child in scope.get_children():
			if child.get_name() not in ENTRY_NAMES:
				out.append(child)
			out.extend(scopes(child))
		return out

	external: set[str] = set()
	for scope in scopes(root):
		for sym in scope.get_symbols():
			if sym.is_global() and (sym.is_referenced() or sym.is_assigned()):
				external.add(sym.get_name())
	for node in tree.body:
		if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
			continue
		external |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

	written = {n.id for n in ast.walk(main) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
	required = [n for n in declared if n in dyn or (n in written and n in external)]
	droppable = [n for n in declared if n not in required]

	gstmt = next(s for s in main.body if isinstance(s, ast.Global))
	print(f"`global` spans lines {gstmt.lineno}-{gstmt.end_lineno} ({(gstmt.end_lineno or 0) - gstmt.lineno + 1} lines) declaring {len(declared)} unique names")
	print(f"required={len(required)}  droppable={len(droppable)}")
	print("\nREQUIRED:", ", ".join(sorted(required)))
	print("\nDROPPABLE:", ", ".join(sorted(droppable)))
	if dyn:
		print(f"\ndynamic-by-string keys: {', '.join(sorted(dyn))}  <- these cannot be judged by name scanning")


def cmd_seams() -> None:
	"""Cut candidates at `main()`'s top-level statement boundaries, ranked by crossing cost.

	Crossing cost = distinct `global`-declared names used on both sides of the cut, i.e. what
	would have to be threaded through a signature or handed back. Zero means a clean move.
	"""
	_, _, main = _module()
	start, end = main.lineno, main.end_lineno or main.lineno
	lines = Path(TARGET).read_text(encoding="utf-8").splitlines()
	declared = set(_declared(main))

	body = [s for s in main.body if not isinstance(s, (ast.Global, ast.Pass))]
	print(f"main() = lines {start}-{end} ({end - start + 1} lines, {len(body)} top-level statements)")
	nested = [n.name for n in ast.walk(main) if isinstance(n, ast.FunctionDef) and n is not main]
	print(f"nested functions: {nested or 'none'}  (none means no closure-capture problem)")

	def names(node: ast.AST) -> set[str]:
		return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

	used = [names(s) & declared for s in body]
	# Boundary i means: statements 0..i stay, statements i+1.. move out as one block.
	rows: list[tuple[int, int, int]] = []
	for i in range(len(body) - 1):
		low = set().union(*used[: i + 1]) if used[: i + 1] else set()
		high = set().union(*used[i + 1 :]) if used[i + 1 :] else set()
		rows.append((body[i].end_lineno or body[i].lineno, len(low & high), body[i + 1].lineno))

	print("\ncrossing | block starts | what it does")
	for _cut, cost, blk in sorted(rows, key=lambda r: (r[1], r[0]))[:22]:
		print(f"  {cost:>3}     |  line {blk:<6} |  {lines[blk - 1].strip()[:62]}")

	# The GUI tail, derived rather than hard-coded: the back half of the entry body, where the cost climbs
	# because locals as well as globals start crossing. A literal line number here went stale the
	# first time the body grew a line above it. Note the very END of it is cheap again (the
	# mainloop call touches almost nothing), so "after the last cheap cut" is not the test.
	half = (start + end) // 2
	late = [(cut, cost) for cut, cost, _block in rows if cut > half]
	if late:
		costs = [cost for _cut, cost in late]
		worst_cut, worst_cost = max(late, key=lambda pair: pair[1])
		print(
			f"\nGUI tail (cuts after line {half}, i.e. the back half of the entry body): {len(late)} boundaries, "
			f"crossing {min(costs)}-{max(costs)}, worst just before line {worst_cut} at {worst_cost}"
		)
		if max(costs) > 6:
			print("   no honest signature at that cost -- needs the controller or a context object.")


def _json_summary(data_file: str) -> dict | None:
	"""Per-file summary from `coverage json`, or None when that file has no data for TARGET.

	Deliberately goes through coverage's CLI rather than its parser classes: the statement set
	is exactly what the reported figures are built from, and the JSON schema is public, whereas
	``coverage.python.PythonParser`` is internal and returns an empty statement set here.
	"""
	out = subprocess.run(
		[
			sys.executable,
			"-m",
			"coverage",
			"json",
			"-q",
			"--include",
			TARGET,
			"--fail-under",
			"0",  # a low total is expected here; it is not a missing file
			"-o",
			"-",
			"--data-file",
			data_file,
		],
		capture_output=True,
		text=True,
		check=False,
	)
	try:
		payload = json.loads(out.stdout)
	except json.JSONDecodeError:
		return None
	if not isinstance(payload, dict):
		return None
	files = payload.get("files")
	if not isinstance(files, dict):
		return None
	for name, info in files.items():
		if Path(name).name != TARGET or not isinstance(info, dict):
			continue
		summary: dict[str, object] = dict(info)
		return summary
	return None


def cmd_exec(argv: list[str]) -> None:
	"""Statements inside the entry body that the given coverage data files actually executed."""
	data_files = argv or [".coverage"]
	_, _, main_fn = _module()
	rng = set(range(main_fn.lineno, (main_fn.end_lineno or main_fn.lineno) + 1))

	tracked: set[int] = set()
	executed: set[int] = set()
	for df in data_files:
		info = _json_summary(df)
		if info is None:
			print(f"  (no coverage data for {TARGET} in {df})")
			continue
		done = set(info.get("executed_lines", []))
		gaps = set(info.get("missing_lines", []))
		tracked |= {ln for ln in done | gaps if ln in rng}
		kept = {ln for ln in done if ln in rng}
		executed |= kept
		print(
			f"  {df}: {len(kept)}/{len(tracked)} of {main_fn.name}()'s statements, deepest line {max(kept, default=0)}"
		)

	if not tracked:
		print("nothing measured -- collect data first (see utils/main_coverage_probe.sh)")
		return
	pct = 100 * len(executed) // len(tracked)
	label = "TOTAL" if len(data_files) == 1 else f"UNION of {len(data_files)} data files"
	print(
		f"{label}: {len(executed)}/{len(tracked)} of {main_fn.name}()'s statements "
		f"({pct}%), deepest line {max(executed, default=0)}"
	)


COMMANDS: dict[str, Callable[[list[str]], None]] = {
	"globals": lambda _argv: cmd_globals(),
	"seams": lambda _argv: cmd_seams(),
	"exec": cmd_exec,
}


def main(argv: list[str]) -> int:
	wanted = [a for a in argv[1:] if not a.startswith("-")]
	flags = [a for a in argv[1:] if a.startswith("--data=")]
	if not wanted:
		wanted = ["globals", "seams"]
	for name in wanted:
		fn = COMMANDS.get(name)
		if fn is None:
			print(f"unknown command {name!r}; choose from {', '.join(COMMANDS)}")
			return 2
		print(f"\n=== {name} ===")
		fn([a.split("=", 1)[1] for a in flags])
	return 0


if __name__ == "__main__":
	sys.exit(main(sys.argv))
