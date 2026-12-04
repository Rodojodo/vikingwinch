# Remaining work: test strategy and plan

What is still left for [testing-strategy.md](testing-strategy.md) and [test-plan.md](test-plan.md) after the conventional tests (FR-024, FR-027, FR-035, SR-003 and the test-plan §4 improvements), and how to finish each item. Written 2026-12-04, after commit `735686d`.

Where this file and the old plan in `~/.claude/plans/` disagree, follow [test-plan.md](test-plan.md). The old plan predates the rewrite, and includes things the plan has since dropped (Toxiproxy, 59 samples, mutation testing, Hypothesis).

Progress tracking stays in the usual places: [test-plan.md](test-plan.md) §3 (Status column) and [results/test-log.md](results/test-log.md) (findings and activities). Update both as each item below is done.

## 1. Writing to finish in testing-strategy.md

- [ ] **Intro (lines 4–9).**
  - Two sentences on what the document is, linking [system-requirements.md](../requirements/system-requirements.md) and the assumptions register ([assumptions-and-open-questions.md](../requirements/assumptions-and-open-questions.md)).
  - Two sentences on how many requirements you chose (8), and the principle behind the choice.
- [ ] **§3 Sub-systems and interfaces.**
  - Describe the request path: React feature → `apiFetch` with the Clerk token → FastAPI router (`backend/domain/*/router.py`) → `backend/auth.py` → repository → async SQLAlchemy → MySQL.
  - Describe the export path: `exportLog.ts` → API clients → ExcelJS template.
  - Link [docs/diagrams/](../diagrams/), [authentication.md](../authentication.md) and [frontend-state-flow.md](../frontend-state-flow.md) rather than redrawing them.
  - Fill the interfaces table, one row per seam, saying what can go wrong at each:

    | Seam | What can go wrong |
    |------|-------------------|
    | frontend ↔ API | JSON contract, auth header |
    | router ↔ auth | the principal; the `provider == "test"` bypass (F-03) |
    | router ↔ repository | partial writes if rollback fails |
    | repository ↔ DB | FKs; SQLite in tests vs MySQL in production |
    | export ↔ API | day logs come back in no fixed order (F-12) |
    | API ↔ Clerk/JWKS | token and key retrieval |
- [ ] **§4 Decomposition chains.**
  - Pick 2–3 system-level requirements of different types.
  - Trace each one System → Integration → Unit, with file references.
  - Candidates:
    - **FR-024:** [test_authz_fr024.py](../../backend/domain/launch/test_authz_fr024.py) → `authorize_winch` in `auth.py` → [test_auth.py](../../backend/domain/auth/test_auth.py).
    - **SR-016:** `/health` → `db_unavailable_handler` (`backend/main.py`) → the DB session (`backend/database/session.py`).
  - Worth noting in the analysis: F-03 (the bypass hid the auth checks), and F-11 (coverage under-reported async code, [results/coverage-greenlet/](results/coverage-greenlet/README.md)).
- [ ] **§6 Overall assessment.** One paragraph. Test-plan §6 "Adequacy" can be reused: strong for FR-024, FR-027 and FR-035; medium for SR-003; weakest for SR-016, QR-016 and QR-014.
- [ ] **§7 Deliberately excluded.** For example iOS, the offline and sync requirements FR-037–FR-040 (not implemented), and load testing. These are your call.
- [ ] **Cleanup.** Delete every `%%` block, `<…>` placeholder and `<!-- guidance -->` comment, then work through the "FINAL CHECK" list at the bottom of the file.

## 2. Runs only you can do

### 2.1 SR-003: live MySQL column

The `benchmarking` environment's database stays private: there is no public TCP proxy, so `MYSQL_PUBLIC_URL` doesn't exist there. Instead, the query runs inside the MySQL container over `railway ssh`, and the report is built locally. Run everything from `backend/`; each command is one line.

- [x] **Check that `railway ssh` works.** This prints only the user and database names:

  ```sh
  railway ssh -s MySQL -e benchmarking -- 'echo "user=$MYSQLUSER db=$MYSQLDATABASE"'
  ```

  If it asks for an SSH key, register one first with `railway ssh keys add`.
- [x] **Fetch the live foreign keys.** This is read-only, and the password expands only inside the container:

  ```sh
  railway ssh -s MySQL -e benchmarking -- 'mysql -B -u "$MYSQLUSER" -p"$MYSQLPASSWORD" "$MYSQLDATABASE" -e "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME, COLUMN_NAME"' > ../docs/testing/results/sr003/live-fks.tsv
  ```

  Keep the whole remote command inside the one pair of single quotes: `railway ssh` wraps `ssh`, which passes it to the container's shell as one string.
- [x] **Build the report:**

  ```sh
  .venv/bin/python scripts/sr003_fk_report.py --live-tsv ../docs/testing/results/sr003/live-fks.tsv --out ../docs/testing/results/sr003/fk-report-live.md
  ```

  If the fetch failed, this stops with an error and writes no report.
- [x] **Expected result:** `day_log.trainee` shows **missing** (F-07), and every other reference shows FK in all three columns. The report also names `live-fks.tsv` as the live column's source.
- [x] **Afterwards:** set the SR-003 status in test-plan §3 to done, and add a row to the test log.

Done 2026-12-04: result as expected, see [results/sr003/fk-report-live.md](results/sr003/fk-report-live.md).

### 2.2 SR-016: recovery after a database outage (20 runs, each release)

- [ ] **To build:** a driver script.
  - It polls `/health` (`backend/main.py:54`) and the database every 0.5 s, and timestamps both on its own clock (test-plan §4).
  - It records the "database online" time and the time of the first 200 response.
- [ ] **Run:** for each run, stop and then restart the MySQL service from the Railway dashboard while the driver polls.
- [ ] **Pass:** in 20 of 20 runs, the first 200 comes ≤ 30 s after the database is back, with no API restart.
- [ ] **Open question: how to prove "no restart".** Two options:
  - Check Railway's deploy logs or uptime.
  - Add a boot ID to `/health`. That is a production code change.
- [ ] **Results:** `results/sr016/`, including each run's times and the summary (n, failures, max).

### 2.3 QR-016: timing (each release)

- [ ] **To build, instrumentation:** `performance.mark` / `measure` in the frontend, from the click to the visible result, written to a log the tester can export.
- [ ] **To build, driver:** picks actions at random, weighted about 90% launch and the rest mainly DI signing (the operational profile, strategy §5).
- [ ] **Run:** about 20 timings per action type, on the test environment.
- [ ] **Pass:** p95 ≤ 0.1 s for local actions and < 1 s for API actions. Launch counts as an API action, because the UI waits for the API (F-08).
- [ ] **Limitation to record:** with about 20 timings, a pass is weak evidence (test-plan §6), and off-airfield timings are optimistic.
- [ ] **Results:** `results/qr016/`.

### 2.4 QR-014: usability (once this campaign)

- [ ] **To build, task sheet:** the participant gets a scenario only, with no UI hints: sign the daily checks, then log 5 launches.
- [ ] **To build, observation form:** one row per phone × browser, recording task success, assists, horizontal scrolling, unreachable controls, and the driver's comments.
- [ ] **Run:** one real driver, 2 phone sizes × 2 Android browsers, in portrait, against the full-stack test environment.
- [ ] **Pass:** the driver completes the task without asking for help.
- [ ] **Results:** `results/qr014/`.

### 2.5 QR-017: documentation review (once this campaign)

- [ ] **To build:** a checklist. For each claim in [docs/diagrams/](../diagrams/), [docs/adr/](../adr/), [authentication.md](../authentication.md) and [frontend-state-flow.md](../frontend-state-flow.md), record:
  - the code location that should match it;
  - a verdict: Match, Mismatch, or Target-not-current (for docs that describe a target design, e.g. the optimistic launch flow);
  - a finding ID for each mismatch.
- [ ] **Pass:** zero open mismatches.
- [ ] **Results:** the checklist and the findings log, e.g. `results/qr017/`.

## 3. Code fixes from the findings

These are production code, so they were left out of the tests-only work. Details are in [results/test-log.md](results/test-log.md).

- [ ] **F-01, F-06: fix `POST /launches/repairs` to the contract the FR-027 tests assert.**
  - The payload gains `worker_sn`.
  - Blank text, or worker = supervisor → 422.
  - Launch missing → 404.
  - Principal not authorised, or worker/supervisor outside the authorised squadron → 403.
  - Store the record as `Repair: X | Worker: W | Sup: S`, the format the export parses.
  - Then remove the 5 `xfail` markers in [test_repair_fr027.py](../../backend/domain/launch/test_repair_fr027.py). Strict mode will fail those rows until you do.
- [ ] **F-03: delete the three `provider == "test"` returns in `backend/auth.py` (lines 217, 234, 244).**
  - This breaks the existing router tests in `backend/domain/launch/test_router.py` and `backend/domain/winch/test_router.py`, which rely on the default "test" principal.
  - Move those tests to the `as_principal` fixture, with seeded operators.
- [ ] **F-07: add a migration for the foreign key on `day_log.trainee` → `operators.service_no`.**
  - First check the Railway data for trainees who aren't operators.
  - Then remove the 2 `xfail` markers in [test_integrity_sr003.py](../../backend/domain/test_integrity_sr003.py).
- [ ] **F-12:** order `get_day_log_from_date` (`backend/domain/day_log/repository.py`) by timestamp, so "the first cable check" means the earliest.
- [ ] **Optional, or raise as issues:**
  - F-04: `authorize_winch` fails open for modes other than `individual_operator`.
  - F-05: duplicated remarks.
  - F-09: the `tests` entry in `pyproject.toml` testpaths doesn't exist.

## 4. Housekeeping

- [ ] Push the branch.
- [ ] Open a PR into `prod` once, so the "No expected failures" check runs ([prod-xfail-gate.yml](../../.github/workflows/prod-xfail-gate.yml)).
- [ ] Add a ruleset on `prod` (GitHub → Settings → Rules → Rulesets) requiring that check.
- [ ] Optional:
  - Test-plan §2 quotes `domain/launch/router.py` at 43% coverage; it was really 78% (F-11).
  - Test-plan §4 has no row for the coverage weakness yet.
- [ ] As each item is done, update its status in test-plan §3 and add a row to [results/test-log.md](results/test-log.md).
