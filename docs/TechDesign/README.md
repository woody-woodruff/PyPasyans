# PyPasyans — Technical Design Documents

**Version:** 0.10.0  
**Last updated:** 2026-12-03  
**Status:** Current — reflects code as of `main`

---

## Document Index

| # | Document | Module(s) | Scope |
|---|----------|-----------|-------|
| 0 | [Architecture Overview](00-Architecture-Overview.md) | All | System architecture, layering, dependency rules |
| 1 | [CLI & Configuration](01-CLI-and-Configuration.md) | `pasyans/cli.py`, `pasyans/config.py` | Argument parsing, TOML config resolution, precedence |
| 2 | [Deck Engine](02-Deck-Engine.md) | `pasyans/deck.py`, `utils/compose_set.py` | Card generation, wedge compositor, RNG |
| 3 | [Board Model](03-Board-Model.md) | `pasyans/model.py` | Pure board state, click logic, match detection |
| 4 | [Web Bridge Server](04-Web-Bridge-Server.md) | `pasyans/webserver.py` | REST API, SSE, pairing, access control |
| 5 | [Web View Provider](05-Web-View-Provider.md) | `pasyans/webview.py` | Card face rendering for web, provider protocol |
| 6 | [GUI Controller](06-GUI-Controller.md) | `pasyans4.py` | Tkinter view controller, pump loop, event routing |
| 7 | [GUI Dialogs](07-GUI-Dialogs.md) | `pasyans/gui_dialogs.py` | Pairing manager, web control dialogs |
| 8 | [GUI Data](08-GUI-Data.md) | `pasyans/gui_data.py` | Data-loading helpers, card ID mapping |
| 9 | [Structured Logging](09-Structured-Logging.md) | `pasyans/log.py` | JSONL logging, event schema |
| 10 | [Card-Set Authoring](10-Card-Set-Authoring.md) | `utils/make_set.py`, `utils/compose_set.py`, `pasyans-wizard.py` | Offline toolchain for producing source directories |

---

## Document Template

Each module document follows this structure:

1. **Purpose** — what the module does and why it exists
2. **Public Interface** — exported classes, functions, constants
3. **Internal Design** — key algorithms, data structures, invariants
4. **Dependencies** — what it imports and why
5. **Thread Safety** — concurrency model and locking strategy
6. **Error Handling** — failure modes and recovery
7. **Configuration** — tunable parameters and their effects
8. **Testing** — how the module is tested, what's covered
9. **Design Decisions** — rationale for non-obvious choices

---

## Architecture Principles

| ID | Principle | Enforcement |
|----|-----------|-------------|
| P1 | Package modules are Tk-free | `pasyans/` modules never import `tkinter` at top level |
| P2 | Single authoritative model | All views read/write the same `BoardModel` instance |
| P3 | Stdlib-only HTTP | No web framework; `ThreadingHTTPServer` only |
| P4 | In-memory composition | No pre-built asset pipeline; faces composited at startup |
| P5 | Operator-gated access | No viewer access without explicit operator approval |
| P6 | Structured logging opt-in | JSONL log only when `--log` is supplied |
| P7 | Config precedence | Built-in defaults < TOML file < explicit CLI flags |
