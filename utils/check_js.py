#!/usr/bin/env python3
"""
utils.check_js -- syntax-check the inline JavaScript in the web views.

The web bridge serves ``pasyans/web/board.html`` (and any future view) with an
inline ``<script>`` block.  There is no JS bundler or linter in this project, so
a stray syntax error would only surface at runtime in a friend's browser.  This
gate extracts each inline ``<script>`` block (those *without* a ``src=``
attribute) and runs ``node --check`` on it, so CI fails on broken JS before it
ships (view-parity §8).

Graceful degradation: if ``node`` is not on PATH the check is skipped with a
warning and exits 0, so contributors without Node aren't blocked.  CI runners
ship Node, so the gate is enforced there.

Usage:  python3 utils/check_js.py [html_file ...]
        (defaults to pasyans/web/*.html)
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# An inline <script> ... </script> with no src= attribute.  The negative
# lookahead on the opening tag skips external scripts (src="...").
_SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)


def _inline_scripts(html: str) -> list[str]:
	return [m.group(1) for m in _SCRIPT_RE.finditer(html)]


def check_file(path: Path) -> list[str]:
	"""Return a list of human-readable syntax errors for *path* (empty = clean)."""
	scripts = _inline_scripts(path.read_text(encoding="utf-8"))
	if not scripts:
		return []
	errors: list[str] = []
	for i, js in enumerate(scripts):
		# node --check needs a file; line numbers in its output are offset by the
		# <script> tag, so we report the block index rather than exact HTML lines.
		with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
			fh.write(js)
			tmp = Path(fh.name)
		try:
			proc = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True)
		finally:
			tmp.unlink(missing_ok=True)
		if proc.returncode != 0:
			detail = (proc.stderr or proc.stdout).strip()
			errors.append(f"{path} <script>#{i + 1}: {detail}")
	return errors


def main(argv: list[str]) -> int:
	if shutil.which("node") is None:
		print("check_js: node not found on PATH — skipping JS syntax check.", file=sys.stderr)
		return 0

	targets = [Path(a) for a in argv] or sorted(Path("pasyans/web").glob("*.html"))
	if not targets:
		print("check_js: no HTML views found; nothing to check.")
		return 0

	all_errors: list[str] = []
	for target in targets:
		all_errors.extend(check_file(target))

	if all_errors:
		print("check_js: JS syntax errors found:", file=sys.stderr)
		for err in all_errors:
			print(f"  {err}", file=sys.stderr)
		return 1

	print(f"check_js: {len(targets)} view(s) OK (node --check).")
	return 0


if __name__ == "__main__":
	raise SystemExit(main(sys.argv[1:]))
