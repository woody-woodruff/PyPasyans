# PyPasyans -- developer convenience targets.
# The CI workflow (lint.sh + pytest) is the source of truth; these wrap it.

PY ?= python3

.PHONY: help install lint format test check run clean

help:
	@echo "make install   - pip install -e '.[dev]' (editable + dev tools)"
	@echo "make lint      - pyflakes + ruff check + ruff format --check"
	@echo "make format    - apply ruff format"
	@echo "make test      - run the pytest suite"
	@echo "make check     - lint + test (what CI runs)"
	@echo "make run       - launch the Tkinter GUI"
	@echo "make clean     - remove caches and build artifacts"

install:
	$(PY) -m pip install -e ".[dev]"

lint:
	bash lint.sh

format:
	$(PY) -m ruff format pasyans/*.py utils/*.py utils/tests/*.py pasyans-4.py pasyans-wizard.py

test:
	$(PY) -m pytest -q

check: lint test

run:
	$(PY) pasyans-4.py

clean:
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
	find . -type d -name __pycache__ -not -path "./docs/archive/*" -exec rm -rf {} +
