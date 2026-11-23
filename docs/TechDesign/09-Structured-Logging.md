# 09 — Structured Logging

**Document ID:** PYP-TD-009  
**Version:** 1.0  
**Status:** Current  
**Module:** `pasyans/log.py`

---

## 1. Purpose

The Structured Logging module provides a JSONL (JSON Lines) audit trail for
the application. When enabled via `--log <path>`, every significant event is
written as a single JSON object per line, enabling machine-readable analysis
with standard tools (`jq`, `grep`, log aggregators).

Logging is **opt-in**: without `--log`, no file is opened and no overhead is
incurred. The module also configures Python's standard `logging` for stderr
output at the appropriate level.

---

## 2. Public Interface

| Symbol | Type | Description |
|--------|------|-------------|
| `setup_logging(log_path)` | `(str \| None) -> logging.Logger` | Configures stderr + optional JSONL file; returns logger |
| `log_event(logger, event, data)` | `(Logger, str, dict) -> None` | Writes a structured event to the JSONL file |

---

## 3. Event Schema

Every JSONL record has this structure:

```json
{
  "ts": "2026-11-23T14:32:01.123456",
  "event": "click",
  "data": {
    "x": 2,
    "y": 1,
    "card_id": 7,
    "matched": true
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `ts` | `str` | ISO-8601 timestamp with microseconds |
| `event` | `str` | Event name (see table below) |
| `data` | `object` | Event-specific payload |

### Event Catalogue

| Event | Trigger | Data Fields |
|-------|---------|-------------|
| `startup` | Application launch | `sources`, `seed`, `rows`, `cols`, `port` |
| `shutdown` | Application quit | `uptime_seconds` |
| `deal` | Board dealt or reset | `seed`, `match_count` |
| `click` | Cell clicked (local or remote) | `x`, `y`, `card_id`, `matched`, `source` |
| `match` | Pair matched | `cell_a`, `cell_b`, `card_id_a`, `card_id_b` |
| `rotate` | Card rotated | `x`, `y`, `old_rot`, `new_rot` |
| `pair_request` | Viewer submits pairing code | `device_id`, `timestamp` |
| `pair_approve` | Operator approves | `device_id` |
| `pair_deny` | Operator denies | `device_id` |
| `pair_block` | Operator blocks | `device_id` |
| `board_open` | Board opened to viewers | *(empty)* |
| `board_close` | Board closed to viewers | *(empty)* |
| `web_start` | Web bridge started | `port`, `host` |
| `web_stop` | Web bridge stopped | *(empty)* |
| `error` | Unhandled exception | `module`, `message`, `traceback` |

---

## 4. Internal Design

### `setup_logging()`

```python
def setup_logging(log_path: str | None) -> logging.Logger:
    logger = logging.getLogger("pasyans")
    logger.setLevel(logging.DEBUG)

    # Stderr handler (always active)
    stderr_handler = logging.StreamHandler()
    stderr_handler.setLevel(logging.INFO)
    stderr_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logger.addHandler(stderr_handler)

    # JSONL file handler (opt-in)
    if log_path:
        _jsonl_file = open(log_path, "a")
        logger.info(f"JSONL log writing to {log_path}")

    return logger
```

### `log_event()`

```python
def log_event(logger: logging.Logger, event: str, data: dict) -> None:
    if _jsonl_file is None:
        return
    record = {
        "ts": datetime.now().isoformat(),
        "event": event,
        "data": data,
    }
    _jsonl_file.write(json.dumps(record) + "\n")
    _jsonl_file.flush()
```

### Module-Level State

The JSONL file handle is stored as a module-level variable `_jsonl_file`.
This is a deliberate simplification: the application is single-process and
the log file is opened once at startup and closed at shutdown. A class-based
approach would add ceremony without benefit at this scale.

---

## 5. Dependencies

| Module | Imports | Reason |
|--------|---------|--------|
| `log.py` | `logging`, `json`, `datetime` | Stderr logging, JSON serialisation, timestamps |

No dependencies on other `pasyans/` modules. Any module can import and use
this without creating circular dependencies.

---

## 6. Thread Safety

The JSONL file handle is **not** protected by a lock. This is safe because:
- `log_event()` is called from the Tk main thread for GUI events
- Web server threads call `log_event()` for pairing/click events
- Python's GIL makes `file.write()` atomic for small writes (< buffer size)
- `flush()` after each write ensures ordering

For a future high-concurrency scenario, a `threading.Lock` around the write
would be needed. At current scale (≤ 10 viewers), this is unnecessary.

---

## 7. Error Handling

| Error | Source | Behaviour |
|-------|--------|-----------|
| Log path not writable | `setup_logging()` | Raises `PermissionError`; caller shows error and exits |
| Disk full during write | `log_event()` | Raises `OSError`; logged to stderr; application continues |
| Non-serialisable data in event | `json.dumps()` | Raises `TypeError`; caller should ensure data is JSON-safe |

---

## 8. Testing

- `utils/tests/test_log.py` covers:
  - `setup_logging(None)` → no file opened, stderr handler active
  - `setup_logging(path)` → file created, valid JSONL written
  - `log_event()` output is valid JSON with correct schema
  - Multiple events produce multiple lines (one per event)
  - Unicode in data fields serialises correctly

---

## 9. Design Decisions

| ID | Decision | Rationale |
|----|----------|-----------|
| D1 | JSONL over structured logging framework | Zero dependencies; `jq`-compatible; trivially parseable |
| D2 | Opt-in file logging | No overhead when not requested; no surprise files on disk |
| D3 | Module-level file handle | Single-process app; class-based DI adds no value here |
| D4 | Flush after every write | Ensures audit trail survives crashes; negligible cost at this event rate |
| D5 | ISO-8601 with microseconds | Sortable, parseable by all tools, unambiguous |
