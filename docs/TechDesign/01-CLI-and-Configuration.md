# 01 — CLI & Configuration

**Document ID:** PYP-TD-001  
**Version:** 1.0  
**Status:** Current  
**Modules:** `pasyans/cli.py`, `pasyans/config.py`

---

## 1. Purpose

The CLI module defines the command-line interface and argument schema. The
Configuration module resolves runtime settings from three sources with a
strict precedence chain:

```
built-in defaults  <  pasyans.toml  <  explicit CLI flags
```

Together they produce a single `argparse.Namespace` that the rest of the
application consumes as its immutable configuration.

---

## 2. Public Interface

### `pasyans/cli.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `build_parser()` | `() -> argparse.ArgumentParser` | Constructs the full argument parser with all flags |
| `parse_args(argv)` | `(list[str]) -> argparse.Namespace` | Parses `argv` and returns the raw namespace |

### `pasyans/config.py`

| Symbol | Type | Description |
|--------|------|-------------|
| `discover_config()` | `() -> Path \| None` | Finds `pasyans.toml` in the current working directory |
| `load_config(path)` | `(Path) -> dict` | Reads and parses a TOML config file |
| `apply_config(args, config)` | `(Namespace, dict) -> Namespace` | Merges config values into the namespace (CLI wins) |

---

## 3. Argument Schema

| Flag | Dest | Type | Default | Description |
|------|------|------|---------|-------------|
| `--sources` | `sources` | `str` | *(required)* | Directory of numbered source card images |
| `--size` | `size` | `int` | `120` | Card face size in pixels |
| `--seed` | `seed` | `int` | `None` | RNG seed for reproducible deals |
| `--rows` | `rows` | `int` | `2` | Board grid rows |
| `--cols` | `cols` | `int` | `2` | Board grid columns |
| `--edge-range` | `edge_range` | `int` | `12` | Edge-value ceiling |
| `--match-once` | `match_once` | `bool` | `False` | Each card participates in at most one match |
| `--no-duplicates` | `no_duplicates` | `bool` | `False` | Suppress duplicate card faces |
| `--border` | `border` | `bool` | `False` | Draw visible border around each card |
| `--port` | `port` | `int` | `None` | Web bridge TCP port (None = disabled) |
| `--host` | `host` | `str` | `"127.0.0.1"` | Web bridge bind address |
| `--split-axis` | `split_axis` | `str` | `"horizontal"` | Split axis for two-row layout |
| `--log` | `log` | `str` | `None` | JSONL log file path |
| `--debug` | `debug` | `int` | `0` | Debug verbosity level |
| `--config` | `config` | `str` | `None` | Explicit path to TOML config file |
| `--dry-run` | `dry_run` | `bool` | `False` | Print resolved config and exit |
| `--self-test` | `self_test` | `bool` | `False` | Run diagnostic self-test and exit |
| `--dump-cards` | `dump_cards` | `bool` | `False` | Print card matrix and exit |

---

## 4. Configuration Resolution Algorithm

```
parse_args(argv)
    │
    ▼
[1] argparse parses argv → Namespace
    │   (explicit flags are set; others use built-in defaults)
    │
    ▼
[2] discover_config()
    │   Checks CWD for pasyans.toml
    │   Returns Path or None
    │
    ▼
[3] [DECISION: --config given?]
    │   YES → config_path = args.config
    │   NO  → config_path = discover_config()
    │
    ▼
[4] [DECISION: config_path is not None?]
    │   NO  → return args unchanged (built-in defaults only)
    │
    ▼
[5] load_config(config_path)
    │   tomllib.load() → dict
    │   Raises TOMLDecodeError on malformed file
    │
    ▼
[6] apply_config(args, config)
    │   For each key in config dict:
    │     a. Normalise: dashes → underscores
    │     b. [DECISION: key is a known dest?]
    │        NO  → log warning "unknown config key: <key>"
    │        YES → [DECISION: was CLI flag explicitly set?]
    │               YES → skip (CLI wins)
    │               NO  → setattr(args, key, value)
    │   Special: grid = [rows, cols] → expands to separate dests
    │
    ▼
[7] Return merged Namespace
```

---

## 5. Precedence Enforcement

The key challenge is distinguishing "user explicitly passed this flag" from
"argparse used the default value." This is solved by comparing the parsed
value against the known default:

```python
# In apply_config():
if getattr(args, key) != _CLI_DEFAULTS[key]:
    # User explicitly set this flag — CLI wins, skip config value
    continue
```

This means a user who passes `--size 120` (the same as the default) will
have it treated as "not explicitly set" and the config file value will win.
This is an accepted trade-off for simplicity; the alternative (custom
`argparse.Action` tracking) adds complexity for negligible benefit.

---

## 6. Internal Design

### `cli.py`

- Single function `build_parser()` constructs the entire parser.
- All flags use `dest=` explicitly to decouple the CLI name from the Python
  attribute name (e.g. `--edge-range` → `edge_range`).
- `parse_args()` is a thin wrapper that calls `build_parser().parse_args(argv)`.

### `config.py`

- `_CLI_DEFAULTS` is a module-level dict mapping dest names to their argparse
  defaults. This is the single source of truth for "what counts as explicit."
- `_INT_KEYS`, `_BOOL_KEYS`, `_PATH_KEYS` classify config values for type
  coercion when reading from TOML.
- `discover_config()` checks only the CWD — no recursive search, no XDG paths.
  This is intentional: the config file is a project-local file.

---

## 7. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `cli.py` | `argparse`, `sys` | Argument parsing |
| `config.py` | `tomllib`, `pathlib`, `logging` | TOML parsing, file discovery, warnings |

Neither module imports Tk, PIL, numpy, or any other package module. They are
fully headless.

---

## 8. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Missing `--sources` | `argparse` | Prints usage, exits code 2 |
| Invalid `--seed` (non-integer) | `argparse` | Prints error, exits code 2 |
| `pasyans.toml` not found | `discover_config()` | Returns `None`; proceeds with defaults |
| Malformed TOML | `load_config()` | Raises `TOMLDecodeError`; caller shows error and exits |
| Unknown config key | `apply_config()` | Logs warning; key is ignored (never silently applied) |
| `--config` path doesn't exist | `load_config()` | Raises `FileNotFoundError`; caller shows error and exits |

---

## 9. Testing

- `utils/tests/test_config.py` covers:
  - Default resolution with no config file
  - Config file override of defaults
  - CLI flag precedence over config
  - Unknown key warning
  - `grid` array expansion
  - Malformed TOML error propagation

---

## 10. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | CWD-only config discovery | Avoids surprising search paths; user always knows which file is loaded |
| D2 | Unknown keys warn, never crash | A typo in config shouldn't prevent the app from starting |
| D3 | `grid` as array in TOML | More natural than separate `rows`/`cols` keys in a config file |
| D4 | No environment variable support | Keeps the precedence chain simple (3 levels, not 4) |
| D5 | `--dry-run` prints resolved config | Lets users verify config resolution without launching the GUI |
