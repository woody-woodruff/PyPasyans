# PyPasyans — Flow & Use-Case Documentation

**Version:** 0.11.0  
**Last updated:** 2026-12-16  
**Status:** Current — reflects code as of `main`

---

## Document Index

| # | Document | Scope |
|---|----------|-------|
| 1 | [System Overview](01-System-Overview.md) | Context diagram, actors, system boundaries |
| 2 | [Use-Case Catalog](02-Use-Cases.md) | Full use-case set with pre/post-conditions and flows |
| 3 | [Process Flows](03-Process-Flows.md) | Step-by-step process flows with decision points |
| 4 | [State Machines](04-State-Machines.md) | Board, pairing, and session state diagrams |
| 5 | [Data-Flow Diagrams](05-Data-Flows.md) | DFD Level 0 and Level 1 |

---

## How to Read These Documents

- **Use cases** follow the standard template: *Actor → Precondition → Main Flow → Alternate Flows → Postcondition*.
- **Process flows** use numbered steps with `[DECISION]` markers for branches.
- **State machines** use `[STATE] --event--> [STATE]` notation with ASCII diagrams.
- **DFDs** use Yourdon/DeMarco notation (processes = circles, stores = open rectangles).

---

## Traceability

Each use case is tagged with the source module(s) that implement it, enabling
traceability from requirements to code:

| Tag | Module |
|-----|--------|
| `[CLI]` | `pasyans/cli.py` |
| `[CFG]` | `pasyans/config.py` |
| `[DECK]` | `pasyans/deck.py` |
| `[MODEL]` | `pasyans/model.py` |
| `[WEB]` | `pasyans/webserver.py` |
| `[VIEW]` | `pasyans/webview.py` |
| `[GUI]` | `pasyans4.py` |
| `[DLG]` | `pasyans/gui_dialogs.py` |
| `[DATA]` | `pasyans/gui_data.py` |
| `[LOG]` | `pasyans/log.py` |
| `[SET]` | `utils/make_set.py` |
| `[WIZ]` | `pasyans-wizard.py` |
