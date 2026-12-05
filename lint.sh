#!/usr/bin/env bash
# lint.sh -- the project's full static-check gate: pyflakes + ruff (lint + format)
# + mypy (type check) + an inline-JS syntax check (node --check).
#
# Exits non-zero on any finding, so it drops straight into CI or a pre-commit
# hook.  Install the checker with:
#     python3 -m pip install -e ".[dev]"
set -euo pipefail
cd "$(dirname "$0")"

python3 -m pyflakes \
    pasyans/*.py \
    utils/*.py \
    utils/tests/*.py \
    pasyans4.py \
    pasyans-wizard.py
echo "pyflakes: clean"

python3 -m ruff check \
    pasyans/ utils/ pasyans4.py pasyans-wizard.py
echo "ruff: clean"

python3 -m ruff format --check \
    pasyans/ utils/ pasyans4.py pasyans-wizard.py
echo "ruff format: clean"

# Type-check gate: mypy over every file listed in pyproject [tool.mypy].files --
# the package, both entry-point scripts, each utils tool script and utils/tests.
# Keep that list exhaustive: a file missing from it is checked by nothing but an
# accidental `mypy .`, which is how utils/ui_snapshot.py carried an error unnoticed.
python3 -m mypy
echo "mypy: clean"

# Inline-JS syntax gate (view-parity §8): node --check the <script> in the web
# views so broken JS can't ship.  Skips gracefully if node isn't installed.
python3 utils/check_js.py
