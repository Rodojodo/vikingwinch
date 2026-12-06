# Orchestrated write: sequence diagram

## Scope note

The parent issue names "Daily Inspection creation" as the example write that
spans two repositories inside one transaction. No write endpoint that writes
through two repositories inside a single transaction exists in this codebase.
Issue **#80 (DI panel: Launch number entry has no write function)** was
expected to introduce the first one, but it was closed with two separate
requests instead: the frontend first sends `POST /winch/{id}/day_log`
(`type: 'di'`) and then, if drum totals were corrected,
`POST /launches/corrections`. Each request commits on its own, so a failed
correction leaves the DI recorded without its corrections.

This document therefore provides two diagrams:

1. **Real-world transaction boundary**: `POST /launches`, in `domain.launch.router`.
   This is the write endpoint in the codebase where the transaction boundary does
   real work — it serialises sequential launch numbers with `SELECT ... FOR UPDATE`
   row locks that are held until the router commits.
2. **Architectural blueprint (orchestrated multi-repo write)**: The target pattern
   governed by ADR 0001, showing how a router would orchestrate two independent
   repositories under a single router-owned commit if DI and corrections were
   made atomic.

---

## 1. `POST /launches` (row-lock serialisation)

The sequence below depicts how `domain.launch.router.create_launch` and
`domain.launch.repository.add_launch` assign sequential launch numbers under
concurrency without committing inside the repository:

```mermaid
sequenceDiagram
    participant Client
    participant Router as launch.router
    participant Session as AsyncSession (db)
    participant DayLogRepo as day_log.repository
    participant Repo as launch.repository
    participant DB as MySQL

    Client ->> Router: POST /launches {squadron_id, winch_id, operator_sn, drum, is_burn}
    activate Router
    Note over Router,Session: get_current_principal has already resolved the operator
    Router ->> Session: authorize_winch / authorize_operator
    Session ->> DB: SELECT winch, operator
    alt squadron or operator does not match the winch
        Router -->> Client: 403 Forbidden
    end
    Router ->> Session: SELECT winches.id ... FOR UPDATE
    Session ->> DB: lock winch row
    Router ->> DayLogRepo: has_finish_day_for_day / has_cable_check_for_day
    DayLogRepo ->> DB: SELECT day_log
    alt day finished, or no cable check today
        Router ->> Session: rollback()
        Router -->> Client: 400 Bad Request
    end
    Router ->> Repo: add_launch(db, squadron_id, winch_id, operator_sn, drum, is_burn)
    activate Repo
    alt is_burn is false
        Repo ->> Session: SELECT winches.id ... FOR UPDATE
        Repo ->> Session: SELECT launch_number ... ORDER BY launch_id DESC LIMIT 1 FOR UPDATE
        Session ->> DB: last numbered launch on this drum
        DB -->> Repo: last_num
        Repo ->> Repo: launch_num = last_num + 1 (or 1)
    else is_burn is true
        Repo ->> Repo: launch_num = None
    end
    Repo ->> Session: db_session.add(Launch(...)); await flush()
    Session ->> DB: INSERT INTO launches (...)
    Repo -->> Router: new_launch
    deactivate Repo
    Router ->> Session: await db.commit()
    Session ->> DB: COMMIT (releases the row locks)
    Router -->> Client: 201 Created, LaunchRead
    deactivate Router
```

### What this diagram is showing

- **The router owns the transaction.** `launch.router.create_launch` calls
  `db.commit()` after the repository returns and `db.rollback()` on any
  exception; `launch.repository.add_launch` never calls `commit()` — only
  `flush()`. This is the rule ADR 0001 documents.
- **Row locks, not retries, serialise numbering.** The winch row is locked
  with `SELECT ... FOR UPDATE` before the last launch number is read, so a
  second concurrent launch on the same winch waits for the first to commit
  and then reads the new number. There is no savepoint or retry loop.
- **`is_burn=True` skips numbering entirely** — burn launches do not receive
  a sequential `launch_number`.
- **Failure:** any exception (including the 400 and 403 checks) rolls back the
  whole transaction in the router's `except` block.

---

## 2. Blueprint: Multi-Repository Orchestrated Write (Issue #80)

[Issue #80](https://github.com/Rodojodo/vikingwinch/issues/80) is closed, but it was
implemented as two separate requests (see the scope note), so this pattern is not in the
code. If signing a Daily Inspection with corrected drum totals is made atomic, it becomes
the codebase's first multi-repository write transaction. Below is the blueprint showing how
that pattern conforms to ADR 0001:

```mermaid
sequenceDiagram
    participant Client
    participant Router as winch.router / day_log.router
    participant Session as AsyncSession (db)
    participant DayLogRepo as day_log.repository
    participant LaunchRepo as launch.repository
    participant DB as MySQL
    Client ->> Router: POST /winch/{id}/day_log {type: 'di', hours, drum_corrections}
    activate Router
    activate Session
    Router ->> DayLogRepo: add_day_log(db, winch_id, payload)
    activate DayLogRepo
    DayLogRepo ->> Session: db_session.add(DayLog(...))
    DayLogRepo ->> Session: await db_session.flush()
    Session ->> DB: INSERT INTO day_log (...)
    DB -->> Session: OK
    DayLogRepo -->> Router: di_log_entry
    deactivate DayLogRepo

opt for each corrected drum (left and/or right per #80)
Router ->> LaunchRepo: add_launch_correction(db, squadron_id, winch_id, operator_sn, drum, launch_num)
activate LaunchRepo
LaunchRepo ->> Session: db_session.add(Launch(...))
LaunchRepo ->> Session: await db_session.flush()
Session ->> DB: INSERT INTO launches (...)
DB -->> Session: OK
LaunchRepo -->> Router: correction_launch
deactivate LaunchRepo
end

Router ->> Session: await db.commit()
Session ->> DB: COMMIT
deactivate Session
Router -->> Client: 201 Created, DayLogRead
deactivate Router
```

### Architectural invariants demonstrated

1. **Transaction boundary at the router:** Only the router calls `db.commit()` (and `db.rollback()` on failure).
2. **Repositories remain decoupled:** `day_log.repository` and `launch.repository` have no
   knowledge of each other, nor do they manage transaction lifetimes.
3. **Atomic failure:** If `add_launch_correction` encounters a failure or constraint error,
   the router's `except` block calls `db.rollback()`, undoing both the launch correction *and* the daily inspection log entry.
4. **Router import contract note:** Implementing this endpoint in `day_log.router` would require adding
   `domain.day_log.router -> domain.launch.repository` to `.importlinter`'s `ignore_imports`, or alternatively placing
   the orchestration in `winch.router` and updating its read-only designation. (`launch.router` already imports
   `day_log.repository` without an `ignore_imports` entry; see `backend-domain-diagram.md`.)


