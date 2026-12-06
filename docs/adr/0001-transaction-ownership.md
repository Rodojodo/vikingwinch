# ADR 0001: Repositories never commit; routers own the transaction

## Context

`backend/domain/{name}/repository.py` modules perform writes via
`db_session.add()`, `db_session.delete()`, and `db_session.flush()`. None of
them call `db_session.commit()`. The transaction is committed one layer up,
in the router: each write endpoint wraps its repository calls in
`try: ... await db.commit()` / `except Exception: await db.rollback(); raise`
— see `domain.launch.router.create_launch`, `create_launch_correction`,
`delete_launch`, `add_remark` and `add_repair`, and
`domain.day_log.router.create_day_log`. (An earlier version of this ADR
described `async with db.begin():` blocks; the routers moved to explicit
commit/rollback in #134, and the rule itself is unchanged.)

`database.session.get_db` yields a session per request and rolls it back on
any unhandled exception or cancellation; it does not commit. Committing is
therefore the responsibility of the router's explicit `db.commit()`.

Two places outside repositories and routers also commit:
`domain.operator.identity.resolve_operator`, which runs inside the
`get_current_principal` dependency before the endpoint body and commits the
operator provisioning, and `domain.reset.service.reset_testvgs`, the
development-only reset.

This split is easy to violate without realising it matters, and is exactly
the kind of rule an AI-assisted edit will silently break: a repository
function that calls `commit()` "for convenience," or a new domain that opens
its own `db.begin()` inside a repository function, will still pass tests
that only exercise that one repository in isolation.

## Decision

- Repository functions (`domain/{name}/repository.py`) call `flush()` when
  they need generated IDs or constraint violations to surface before the
  function returns. They never call `commit()`, and never open
  `db.begin()` or `db.begin_nested()` for the purpose of committing.
- Router functions (`domain/{name}/router.py`) call `db.commit()` exactly
  once per request that performs a write, after every repository call, and
  call `db.rollback()` on any exception. If a future endpoint needs to call
  two repositories' write functions as one atomic unit, both calls go before
  the same router-owned commit — the repositories are not changed to know
  about each other or about transactions at all.
- A repository function may still use `db_session.begin_nested()`
  internally as a *savepoint* for its own retry logic — this is not an
  exception to the rule, because a savepoint has no independent commit; it
  either rolls back to itself or is released back into the still-open outer
  transaction the router owns. No repository currently does this:
  `launch.repository.add_launch` serialises launch numbering with
  `SELECT ... FOR UPDATE` row locks inside the router's transaction instead.

## Consequences

- A repository function is safe to call from more than one router without
  auditing it for accidental partial commits.
- Read-only endpoints that call multiple repositories' read functions in
  sequence (`winch.router.get_winch_day_data`, `get_export_data`,
  `get_bf_info`) never commit: they run in SQLAlchemy's implicit transaction,
  which `get_db` closes without committing, and there is no write to make
  atomic.
- No endpoint currently exists that calls two different domains' *write* functions inside one transaction. The rule
  above is written to
  hold in that case too, but it is untested by the current codebase — see
  the note in `docs/diagrams/backend-orchestrated-write-sequence.md`. Issue
  #80, which was expected to introduce the first such write, was closed
  with two separate requests instead (see that note), so the gap remains.
- A reviewer (including an AI assistant) checking a new write endpoint has
  one thing to check: does `commit` only ever happen in the router, never
  inside `domain/*/repository.py`. Test fixtures commit
  directly against the session to set up rows (`test_repository.py`,
  `test_router.py` files) — that's expected and out of scope for this rule.
  `grep -rn "\.commit(" backend/domain/ --include='repository.py'`
  should always return nothing.
