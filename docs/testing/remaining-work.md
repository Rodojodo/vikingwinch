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

- [x] **Trial outages by hand** (2026-12-05): a MySQL restart (about 6 s down) and a 30 s stop. See [results/sr016/trial-2026-12-05/](results/sr016/trial-2026-12-05/README.md).
- [x] **Driver:** `backend/scripts/sr016_recovery.py`, with tests in `backend/domain/test_recovery_sr016.py`.
  - **Fault:** stops the MySQL deployment through Railway's API (`deploymentStop`), and restarts it 30 s later (`deploymentRestart`).
  - **Health:** polls `/health` every 0.5 s, without waiting for earlier requests. Each request waits up to 30 s.
  - **Database online:** a probe inside the API container, over `railway ssh`, tries `SELECT 1` every 0.5 s. The driver timestamps both on this machine's clock (test-plan §4).
  - **No restart:** the API container's PID 1 (the uvicorn parent) must keep the same ID and start time, and the API's deployment must not change. This settles the old open question without a code change.
- [x] **Setup, once:** Railway CLI 5 or later, for `railway api`. The AUR package is stuck at 4.43, so 5.77.2 is downloaded next to it. Each command is one line:

  ```sh
  mkdir -p ~/.local/opt/railway-5.77.2
  curl -fsSL https://github.com/railwayapp/cli/releases/download/v5.77.2/railway-v5.77.2-x86_64-unknown-linux-musl.tar.gz | tar -xz -C ~/.local/opt/railway-5.77.2
  ```
- [x] **Run**, from `backend/`. Load the ssh key first with `ssh-add`, because each run opens three ssh sessions. `--check` tries every part once without stopping anything. The full run then takes about 30 minutes. Each command is one line:

  ```sh
  .venv/bin/python scripts/sr016_recovery.py --check
  .venv/bin/python scripts/sr016_recovery.py
  ```

  - If the driver stops while MySQL is stopped (an error, or Ctrl-C), it restarts MySQL first. Press Ctrl-C only once.
  - If MySQL hasn't come back within 3 minutes of a restart, the driver stops and says so. Redeploy MySQL from the dashboard; its data is on its volume.
  - If `ssh-add` says it can't reach the agent, start one first with `eval (ssh-agent -c)` in fish.

  Done 2026-12-05: 20 of 20 passed. See [results/sr016/](results/sr016/README.md).
- [x] **Pass:** in 20 of 20 runs:
  - every request during the outage gets a 503 with `Retry-After: 5`, however long it takes (decision 2026-12-05);
  - the first 200 comes ≤ 30 s after the probe first reaches the database again;
  - the container is not restarted or redeployed. A worker that uvicorn replaces by itself is fine: only a restart that needs someone to step in counts (decision 2026-12-05).
- [x] **Results:** `results/sr016/<run id>/`: `health.csv`, `db.csv` and `runs.csv`, written as it goes, and `summary.md` (n, failures, slowest recovery).
- [x] **Afterwards:** set the SR-016 status in test-plan §3, record whether F-15 was confirmed, and add rows to the test log.

### 2.3 QR-016: timing (each release)

- [x] **Instrumentation:** an in-page timer that the driver injects (`backend/perf/timing.ts`), in place of `performance.mark` in the app, so no app code changes. It records from the click event's timestamp to the first animation frame showing the expected response.
- [x] **Driver:** `backend/perf/qr016.spec.ts` (Playwright, your installed Chrome, Pixel 7 viewport). It picks actions at random: 90% launch, otherwise a new day (reset, retrieve from cloud, sign DI, sign on, sign cable check). It keeps going until launch, DI sign and retrieve each have 59 timings (test-plan §6: then the max bounds the p95 with 95% confidence).
- [x] **Trial runs** (2026-12-04, 2 timings per action): every timing ok, in both profiles. See [results/qr016/trial-2026-12-04/](results/qr016/trial-2026-12-04/).
- [x] **Full runs**, from `backend/`. Each command is one line; each run resets the testvgs day on benchmarking many times.

  ```sh
  npm run perf:qr016
  npm run perf:qr016:throttled
  ```

  - The normal run takes about 15 minutes; the throttled one takes longer.
  - If the session has expired, the run stops at once and says so. Sign in again with `npm run perf:login`.
  - Each run writes `results/qr016/<run id>/timings.csv`, as it goes, and `summary.md`.

  Done 2026-12-04: both runs completed (normal 12 min, throttled 16 min), see [results/qr016/](results/qr016/README.md).
- [ ] **Pass:** p95 ≤ 0.1 s for local actions and < 1 s for API actions. Launch counts as an API action, because the UI waits for the API (F-08). "Retrieve data from cloud" is the local action: once the DI screen has loaded, it only fills the fields from data already fetched.
  - Result: every p95 is within its limit in both profiles. The 95% bound on p95 is within its limit for every action except Sign on to winch when throttled (1064 ms; its p95 is 985 ms).
  - Still to decide: whether the verdict uses the p95 or the 95% bound, and whether the throttled profile counts towards it.
- [x] **Limitations to record** (in [results/qr016/README.md](results/qr016/README.md)):
  - **Emulation:** Pixel 7 emulation in desktop Chrome, not a real phone.
  - **Throttled profile:** it adds 150 ms to each API and Clerk request, on top of this machine's own network, so it is slightly pessimistic (F-13).
  - **End point:** the timer stops just before the frame is painted, so the paint itself isn't counted.
  - **Location:** off-airfield timings are optimistic. One session at the airfield, with a real phone, is still to do (test-plan §4).
- [x] **Afterwards:** set the QR-016 status in test-plan §3, and add rows to the test log.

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
  - F-15: set a short database connect timeout in `database/session.py` (e.g. `connect_args={"connect_timeout": 2}`), so outage requests get their 503 quickly instead of after 10 s.

## 4. Housekeeping

- [ ] Push the branch.
- [ ] Open a PR into `prod` once, so the "No expected failures" check runs ([prod-xfail-gate.yml](../../.github/workflows/prod-xfail-gate.yml)).
- [ ] Add a ruleset on `prod` (GitHub → Settings → Rules → Rulesets) requiring that check.
- [ ] Optional:
  - Test-plan §2 quotes `domain/launch/router.py` at 43% coverage; it was really 78% (F-11).
  - Test-plan §4 has no row for the coverage weakness yet.
- [ ] As each item is done, update its status in test-plan §3 and add a row to [results/test-log.md](results/test-log.md).
