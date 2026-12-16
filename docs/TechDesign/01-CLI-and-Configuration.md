# 01 — CLI & Configuration

**Document ID:** PYP-TD-001  
**Modules:** `pasyans/cli.py` (argument parser), `pasyans/config.py` (config-file loading + merge)
**Status:** implemented · **Last updated:** 2026-12-15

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

| Flag | Type / default | Notes |
|---|---|---|
| `--seed` | int, optional | RNG seed for the deck shuffle; also the default back-assignment seed |
| `--rows` | int, `5` | Grid rows; independent of deck size |
| `--cols` | int, `8` | Grid columns |
| `--size` | int, `96` | Card width in px; height derived from card ratio |
| `--border` | int, `16` | Margin around the grid |
| `--edge-range` | float, `0.07` | Fraction of a card's width treated as an edge strip for rotation matching |
| `--match-once` | flag | Match each card at most once per move evaluation |
| `--no-duplicates` | flag | Reject duplicate cards when building a deck from images |
| `--split-axis` | enum (`h`,`v`,`random`), `random` | Axis along which source images are split when compositing faces |
| `--port` | int, `8765` | Web bridge port |
| `--config` | path, optional | JSON config file; CLI flags override it |
| `--debug` | flag | Shortcut for `--log-level debug` |
| `--self-test` | flag | Run geometry + deck-discipline invariant checks, print PASS/FAIL, exit before any window opens |
| `--dry-run` | flag | Build the deck, print it, exit before opening any window |
| `--dump-cards` | path, optional | Compose every face into this directory (plus `sheet.png`) and exit without opening the game window |
| `--version` | flag | Print the version string and exit |
| `--idle-safe` | flag | Re-exec this script as an independent process and return immediately (for running from IDLE) |
| `--list-sources` | flag | Report which source files the pool loader accepted or rejected, then exit |
| `--cards` | int, optional | Deck size override |
| `--void` | int, optional | Number of empty cells (voids) on the board |
| `--debug` | flag | Show the debug text panel at the bottom of the window (hidden by default); card clicks log state lines to it |
| `--sources` | path, optional | Directory of numbered source images used to composite card faces (dest `source_images`). Falls back to procedural placeholders if omitted |
| `--slot-img-file` | path, optional | Per-slot image assignment file |
| `--card-backs` | enum (`pattern`,`gifs`,`sources`,`random`), `pattern` | What goes on the back of a card; `random` is a synonym for `sources` |
| `--back-dir` | repeatable path | Extra directories of card-back images; also auto-discovers `./backs/` under web and source-image dirs |
| `--back-seed` | int, optional | Seed for random per-slot back assignment; defaults to `--seed`, else fresh each run |
| `--no-card-back-images` | flag | Deprecated alias for `--card-backs pattern` |
| `--log-level` / `--log` | enum (`debug`,`info`,`warning`,`error`), `info` | Console log level; a config-file `log` key sets the default |
| `--log-file` | path, optional | Write size-rotating diagnostics to this file in addition to the console |
| `--log-max-bytes` | int, `1_000_000` | Rotation threshold for `--log-file` |
| `--log-backup-count` | int, `3` | Rotated backups kept |
| `--session-ttl` | int, `3600` | Seconds a paired web session stays valid without reconnecting |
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
