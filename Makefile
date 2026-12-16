# PyPasyans -- developer convenience targets.
# The CI workflow (lint.sh + pytest) is the source of truth; these wrap it.

PY ?= python3

.PHONY: help install lint format test check cov cov-full run gui-smoke clean

help:
	@echo "make install   - pip install -e '.[dev]' (editable + dev tools)"
	@echo "make lint      - pyflakes + ruff check + ruff format --check + mypy + inline-JS check"
	@echo "make format    - apply ruff format"
	@echo "make test      - run the suite, then gate coverage per scope (package floor from [tool.coverage.report])"
	@echo "make check     - the full gate: lint + test (what 'committed code must pass')"
	@echo "make cov       - package-only coverage report (the gated scope)"
	@echo "make cov-full  - everything the suite reaches, scripts included (no floor)"
	@echo "make run       - launch pasyans4.py"
	@echo "make gui-smoke - launch the real app, probe it over HTTP, shut it down clean"
	@echo "                 (needs a window server; NOT part of make check)"
	@echo "make clean     - remove caches and build artifacts"

install:
	$(PY) -m pip install -e '.[dev]'

# Same command CI runs: lint.sh scopes each checker explicitly, which matters because
# `pyflakes .` walks .venv/, build/ and .scratch/ and reports findings in all three.
lint:
	bash lint.sh

format:
	$(PY) -m ruff format .

test:
	$(PY) -m pytest
	@echo ""
	@echo "== Coverage — gated scope (pasyans/ package only) =="
	# coverage enforces fail_under from pyproject.toml itself and exits non-zero when the
	# reported TOTAL falls below it, so no separate check is needed here.
	$(PY) -m coverage report --include="pasyans/*"

check: lint test

cov:
	$(PY) -m coverage report --include="pasyans/*"

# No floor here on purpose: the scripts are reported for information, and their number
# moves every time main() shrinks. See docs/PLAN-modular-event-loop-refactor.md.
cov-full:
	$(PY) -m coverage report --include="pasyans/*,pasyans4.py,pasyans-wizard.py"

run:
	$(PY) pasyans4.py

# Runs main() end to end -- startup, board build, web bridge, SIGTERM teardown. Nothing
# in `make test` gets there, so this is the safety net for edits inside main().
gui-smoke:
	./utils/gui_smoke.sh

clean:
	rm -rf build dist *.egg-info .pytest_cache .ruff_cache htmlcov .coverage
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
