# Documentation review against the code

Date: 2026-12-06
Branch: `142-test-requirements-based-test-campaign-instrumentation-and-ci-quality-gates`

## Scope

Each document was read and every checkable claim compared with the code, config
and CI workflows in the repository.

Reviewed:

- `readme.md`
- `backend/railway.md`
- `docs/authentication.md`
- `docs/frontend-state-flow.md`
- `docs/adr/0001-transaction-ownership.md`
- `docs/adr/0002-composed-reducer-per-aggregate.md`
- `docs/diagrams/backend-domain-diagram.md`
- `docs/diagrams/backend-orchestrated-write-sequence.md`
- `docs/diagrams/frontend-feature-diagram.md`
- `docs/diagrams/frontend-optimistic-launch-flow.md`
- `docs/diagrams/frontend-winch-day-session-lifecycle.md`

Not reviewed:

- `docs/testing/*` and `docs/requirements/*`: out of scope.
- `docs/techniques.md`: a temporary file, to be deleted.
- `vikingwinch-frontend/README.md`: deleted on purpose (an old file).

## Result summary

| Outcome | Count |
|---|---|
| Documents updated to match the code | 11 |
| Problems in the code or config left unfixed | 6 |
| Items outside the repository confirmed by the owner | 4 |
| Items still unverified | 2 |

## 1. Fixed in the documents

### `readme.md`

| Problem | Update |
|---|---|
| Said the database layer uses SQLModel; nothing imports it. | Now says async SQLAlchemy (asyncmy) with Alembic. |
| Python `>=3.9`; the models use `int \| None` syntax, which needs 3.10+. | Python 3.11+ (Docker image 3.11, CI 3.12). |
| Node `>=18`; Vite 8 needs 20.19+ and jsdom 30 needs 22.22+ or 24.15+. | Node 22.22+ or 24.15+ (CI uses 22). |
| Frontend setup only mentioned the Azure variables; Clerk is the default provider. | Asks for `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`; Azure variables only for `VITE_AUTH_PROVIDER="msal"`. |
| Said to create `backend/.env` with six variables. The real template is the root `.env.example`, which Docker Compose and `auth.py` both read, and which also holds `DB_ROOT_PASSWORD` and the `CLERK_*` values. | Now `cp .env.example .env` at the repository root, then fill in the Clerk values. |
| `docker compose up -d` also starts the backend container on port 8000, which clashes with the local `uvicorn` step. | Now `docker compose up -d db`, with a note explaining why. |
| Infrastructure line said Docker is only for the database. | Mentions the containerised backend (`backend/Dockerfile`, also used on Railway). |

### `backend/railway.md`

| Problem | Update |
|---|---|
| Stray text `rail` after the deploy button link. | Removed. |

### `docs/authentication.md`

| Problem | Update |
|---|---|
| Said Clerk (and Graph) are called "on first sign-in". `resolve_operator` calls the provider on every authenticated request and refreshes the operator row each time. | Now says every authenticated request. |
| Clerk requirements were incomplete. The code also needs a first and last name, accepts `service_no` in place of `operator_sn`, and rejects a service number already linked to another identity. | Added. |
| MSAL tenant check missing. A `tid` that differs from `MSAL_GRAPH_TENANT_ID` gets a 403. | Added. |
| The 403 and 503 lists left out the provisioning failures and the "Clerk or Graph unreachable" cases. | Added. |
| Said a partly configured provider is rejected "at startup/request time". It is only checked per request (503). | Corrected. |
| `APP_TIMEZONE=UTC` listed in the reset config; nothing reads it. | Removed. |
| Reset endpoint in production described as "denied". It returns 404 for any `ENVIRONMENT` other than `local` or `preview`. | Corrected. |
| Example `squadron_id="123 VGS"`; the data uses `123vgs`. | Corrected. |
| Said users may read other operators in their squadron, without saying how. `GET /operators/{service_no}` only returns the caller. | Clarified: other operators come through `GET /squadrons/{squadron_id}/operators`. |
| Token-validation step 9 omitted operator resolution. | Added. |

### `docs/adr/0001-transaction-ownership.md`

| Problem | Update |
|---|---|
| Described routers using `async with db.begin():`. Since #134 they use `try: ... await db.commit()` / `except: await db.rollback()`. | Rewritten to the current mechanism. The rule itself (repositories never commit) still holds and was confirmed with grep. |
| Named `add_remark_to_launch` / `add_repair_to_launch` as endpoints; those are repository functions. | Now names the router functions `add_remark`, `add_repair` and `create_launch_correction`. |
| Cited `launch.repository.add_launch`'s "collision-retry loop" with `begin_nested()`. There is no such loop: numbering is serialised with `SELECT ... FOR UPDATE`. | Corrected. |
| The suggested `grep` check included `router.py`, so it would flag the routers' own commits. | Now searches `repository.py` only. |
| Did not mention the commits outside repositories and routers. | Notes `operator.identity.resolve_operator` (inside the auth dependency) and `reset.service.reset_testvgs`. |
| Said read-only endpoints use "autocommit-per-statement". | Now says they run in SQLAlchemy's implicit transaction, which `get_db` closes without committing. |
| Referred to an open issue for the multi-repository gap. | Notes that #80 is closed without closing the gap (see section 2, item 4). |

### `docs/diagrams/backend-orchestrated-write-sequence.md`

| Problem | Update |
|---|---|
| Diagram 1 showed a savepoint retry loop on a `UNIQUE` violation, inside `async with db.begin()`. | Redrawn from the code: permission checks, winch row lock, finish-day and cable-check checks (400), numbering under `FOR UPDATE`, flush, then router `commit()`. |
| Scope note said #80 would introduce the first multi-repository write. #80 is closed and was done as two separate requests (DI, then `POST /launches/corrections`). | Updated, including the consequence that the two writes aren't atomic. |
| Blueprint used `db.begin()`. | Uses the router-owned `commit()`/`rollback()`. |

### `docs/diagrams/backend-domain-diagram.md`

| Problem | Update |
|---|---|
| Said `ignore_imports` is exhaustive: "There are no others". Five current imports break the contract, and `lint-imports` is not installed or run in CI. | Added a "Not enforced" note listing the five imports. |
| Endpoint table said `POST /launches` reads `launch` only; it also reads `day_log`. | Corrected. |
| Endpoints missing from the table. | Added `POST /launches/corrections`, `GET /launches`, `GET /winch/{id}/day_log`, `GET /winch/{id}/hours`, `GET /squadrons/{id}/winch_status` and `POST /dev/reset-testvgs`. |
| Domain list left out `operator/identity.py` and `domain/reset/`. | Added, noting that `reset` isn't in the contract. |

### `docs/frontend-state-flow.md`

| Problem | Update |
|---|---|
| The pipeline and section 4 imply a root/composed reducer; none exists (each provider calls `useReducer` on its own reducer). | Marked as the pattern to follow if one is ever added. |
| Closing claim of "zero unneeded re-renders". `LaunchOpsProvider` and `TraineeOpsProvider` pass inline context values, and the no-op guards aren't implemented. | Corrected, and the current memoization status added. |
| No-op guards 2 and 3 read as if implemented. | Marked "Recommended; not yet implemented". |

### `docs/adr/0002-composed-reducer-per-aggregate.md`

| Problem | Update |
|---|---|
| Domain event names (`remarks/added` and others) read as if they exist in code; they don't. | Noted as design vocabulary; the code dispatches only the action types. |
| Said `LaunchOpsProvider` takes `traineeSn` as a prop; it does, but never uses it. | Noted; the trainee override is passed per call to `executeLaunch`. |
| Repairs not mentioned. | Noted that repairs go through the same `addRemark` callback, formatted as a remark. |

### `docs/diagrams/frontend-feature-diagram.md`

| Problem | Update |
|---|---|
| Claimed a strict `app → features → core` rule. Seven feature files import `app/hooks/useSessionIdentity`; only the sibling-feature rule is enforced. | Corrected. |
| `auth` slice described as an MSAL context with a Graph client and token acquisition. It holds MSAL config and types only; Clerk and token handling are in `main.tsx` and `App.tsx`. | Corrected. |
| Said `RemarksRepairsPanel` submits remarks itself. `WinchTabContent`'s `addRemark` posts them. Repairs are posted as remarks; `POST /launches/repairs` is never called by the frontend. | Corrected. |
| DI flow left out the corrections request; sign-on flow left out `SignOnPanel` posting directly. | Added. |
| Said `FinishDayPanel` calls `handleExportLog`. It calls `finishDay`; export is in `SkylogValues`. | Corrected. |
| `winch-ops` row left out `DevResetDayControl`. | Added. |

### `docs/diagrams/frontend-winch-day-session-lifecycle.md`

| Problem | Update |
|---|---|
| Showed a "Show skylog values" / "Back" flow. There is none; skylog is only reached after the day is finished. | Removed; `closed` now names `skylog` as its view. |
| Hydration routing was missing the "day already finished → skylog" branch. | Added. |
| `recordDI(null, hours)`; the signature is `recordDI(hours)`. The corrections request was missing. | Corrected and added. |
| Initial sign-on shown going through `DayOps.recordSignOn`. `SignOnPanel` posts it directly, so `RECORD_SIGN_ON` isn't dispatched; `recordSignOn` is only used for a mid-day trainee change. | Corrected, and the trainee-change path added. |
| Cable check (required before launches) missing. | Added. |
| `finishDay(details)`; the signature is `finishDay(hours)`. | Corrected. |
| `loading` view described as a spinner; it renders nothing. | Corrected. |
| Sign-on condition said "no sign-on for the current operator". The code checks whether the latest sign-on is by a different operator. | Corrected. |

### `docs/diagrams/frontend-optimistic-launch-flow.md`

| Problem | Update |
|---|---|
| Referred to the backend's "savepoint retry loop". | Now refers to the `SELECT ... FOR UPDATE` row lock. |
| Said a launch failure is "caught in UI". `LaunchPanel` only logs it to the console; the operator sees nothing. | Corrected. |

## 2. Unfixed: problems in the code or config

| # | Location | Problem |
|---|---|---|
| 1 | `start.fish`, `stop.fish` | Hard-code `~/PycharmProjects/vikingwinch` as the repository root, so they fail anywhere else. `start.sh` and `stop.sh` work out the path themselves. |
| 2 | `start.sh`, `start.fish` | `docker compose up -d` starts the backend container on port 8000, then the script also runs `uvicorn` locally on 8000, so the local server fails to bind. Starting only `db` (as the readme now does) would fix it. |
| 3 | `backend/.importlinter`, CI | The contract is not enforced (`import-linter` isn't in `requirements.txt` or CI), and five imports break it: `launch.router → day_log.repository`, `launch.router → winch.model`, `launch.repository → winch.model`, `winch.repository → day_log.model`, `operator.identity → squadron.model`. |
| 4 | DI flow (`WinchTab.tsx`, `POST /launches/corrections`) | The DI and its drum corrections are two separate requests that commit separately. If the corrections fail, the DI stays recorded without them. |
| 5 | `backend/database/session.py` | If `ENVIRONMENT=production` and no DB password is set, it imports `azure.identity`, which is not in `requirements.txt`. |
| 6 | `backend/uv.lock`, `backend/pyproject.toml` | `uv.lock` says `requires-python = ">=3.14"`, but `pyproject.toml` has no `[project]` table, and `uv run` uses Python 3.12. |

## 3. Outside the repository: confirmed by the owner

| Item | Result |
|---|---|
| The Clerk dashboard has a JWT template `vikingwinch_api` with audience `vikingwinch_api`, and every user has a first name, last name, `operator_sn` and `squadron_id`. | Confirmed |
| Railway production sets `ENVIRONMENT=production`, `CORS_ALLOWED_ORIGINS` and the `CLERK_*` variables, and leaves `ADMIN_OPERATOR_SERVICE_NOS` empty. | Confirmed |
| `railway.com/deploy/V-FNsC` (changed from `Dp8lzO`) is the correct deploy template. | Confirmed |
| `vikingwinch-frontend/README.md` was deleted on purpose; it was an old file. | Confirmed |

## 4. Still unverified

| Item | Why |
|---|---|
| "100ms – 1500ms" launch latency in `frontend-optimistic-launch-flow.md` | Needs measurement. See the QR-016 results in `docs/testing/results/qr016/`. |
| "mobile and airfield tablets" framing in `frontend-state-flow.md` | Describes the intended devices, not something the code can show. |
