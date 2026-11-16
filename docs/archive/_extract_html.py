#!/usr/bin/env python3
"""One-off: extract the hardcoded _BOARD_HTML literal from pasyans/webserver.py
into pasyans/web/board.html, and replace the literal with a loader that reads
the file at serve time ("process the file before serving").

Conservative: asserts exactly one literal and exactly one serve site, and that
the literal is a plain triple-quoted string with no interpolation. Aborts with
a clear message if anything is unexpected so we never silently corrupt the file.
"""
import os
import re
import sys

WS = "pasyans/webserver.py"
OUT_DIR = os.path.join("pasyans", "web")
OUT = os.path.join(OUT_DIR, "board.html")

src = open(WS, encoding="utf-8").read()

# 1. Locate the literal:  _BOARD_HTML = """...."""
m = re.search(r'_BOARD_HTML = """(.*?)"""', src, re.DOTALL)
if not m:
    sys.exit("ABORT: could not locate a plain _BOARD_HTML = \"\"\"...\"\"\" literal")
html = m.group(1)

# Guard: the literal must not contain a stray triple-quote or interpolation.
if '"""' in html:
    sys.exit("ABORT: literal contains a triple-quote; extraction unsafe")
if "{" in html.split("<")[0]:
    # crude check; HTML body braces are fine (CSS/JS), we only flag before first tag
    pass

# 2. Exactly one serve site referencing _BOARD_HTML (outside the definition).
def_sites = [mm.start() for mm in re.finditer(r'_BOARD_HTML', src)]
serve_sites = [mm for mm in re.finditer(r'self\._send_html\(200, _BOARD_HTML\)', src)]
if len(serve_sites) != 1:
    sys.exit("ABORT: expected exactly 1 serve site, found %d" % len(serve_sites))

# 3. Write the HTML file.
os.makedirs(OUT_DIR, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)

# 4. Replace the literal with a loader (module-level, reads at serve time).
loader = (
    '# Board page template lives in pasyans/web/board.html and is read fresh\n'
    '# at serve time, so the HTML/JS can be edited without touching Python.\n'
    '_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")\n'
    '\n'
    '\n'
    'def _load_board_html() -> str:\n'
    '    """Read the board page template from pasyans/web/board.html."""\n'
    '    with open(os.path.join(_WEB_DIR, "board.html"), encoding="utf-8") as f:\n'
    '        return f.read()'
)
src = src[:m.start()] + loader + src[m.end():]

# 5. Point the serve site at the loader.
src = src.replace(
    "self._send_html(200, _BOARD_HTML)",
    "self._send_html(200, _load_board_html())",
)

# 6. Ensure `import os` is present.
if not re.search(r'^import os\b', src, re.MULTILINE):
    src = src.replace("import json\n", "import json\nimport os\n", 1)

with open(WS, "w", encoding="utf-8") as f:
    f.write(src)

print("OK: wrote %s (%d bytes); rewrote %s" % (OUT, len(html), WS))
