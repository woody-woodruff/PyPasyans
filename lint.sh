#!/usr/bin/env bash
# lint.sh -- run pyflakes over every source file in the project.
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
    pasyans-4.py \
    pasyans-wizard.py
echo "pyflakes: clean"

python3 -m ruff check \
    pasyans/ utils/ pasyans-4.py pasyans-wizard.py
echo "ruff: clean"

python3 -m ruff format --check \
    pasyans/ utils/ pasyans-4.py pasyans-wizard.py
echo "ruff format: clean"
