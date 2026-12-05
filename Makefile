# PyPasyans -- developer convenience targets.
# The CI workflow (lint.sh + pytest) is the source of truth; these wrap it.

PY ?= python3

.PHONY: help install lint format test check cov run clean

help:
	@echo "make install   - pip install -e '.[dev]' (editable + dev tools)"
	@echo "make lint      - pyflakes + ruff check + ruff format --check"
	@echo "make format    - apply ruff format"
	@echo "make test      - run the suite, then gate coverage per scope (package, entry points)"
	@echo "make check     - lint + test (what CI runs)"
	@echo "make cov       - coverage of the pasyans package, against the 75% floor"
	@echo "make cov-full  - coverage of everything the suite reaches, scripts included (no floor)")
	@echo "make run       - launch the Tkinter GUI"
	@echo "make clean     - remove caches and build artifacts"

install:
	$(PY) -m pip install -e ".[dev]"

lint:
	bash lint.sh

format:
	ruff format pasyans pasyans4.py pasyans-wizard.py utils/*.py utils/tests/*.py

test:
	$(PY) -m pytest -q
	@echo "-- gate: pasyans package (measured 86% on 2026-12-05)"
	$(PY) -m coverage report --include="pasyans/*" --skip-covered --fail-under=84
	@echo "-- gate: entry-point scripts (measured 22%; pasyans4.py is GUI state driven by main())"
	$(PY) -m coverage report --include="pasyans4.py,pasyans-wizard.py" --fail-under=20

check: lint test

# Measurement scope and the overall backstop live in pyproject.toml ([tool.coverage]);
# `make test` adds the per-scope floors.  This just re-reads the stored data file.
cov:
	$(PY) -m coverage report

run:
	$(PY) pasyans4.py

clean:
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
	find . -type d -name __pycache__ -not -path "./docs/archive/*" -exec rm -rf {} +
