# Test plan: priority, scaffolding and lifecycle

Covers the eight requirements selected in [testing-strategy.md](testing-strategy.md), which sets their techniques, levels and fit criteria. This plan adds priority, scaffolding and instrumentation, and the lifecycle. Code references are to commit `27f4351` on branch `142-test-requirements-based-test-campaign-instrumentation-and-ci-quality-gates`.

## 1. Priority

I rank by **severity** (the consequence if the requirement fails in use, set by its type in the strategy), then by **likelihood** (how likely the current code is to fail it). Safety and security come first because no likelihood makes their failure acceptable. Effort follows severity:

- **Critical:** written test-first, every case automated, run on every PR and must pass before merge.
- **Major:** the strategy's technique applied in full, automated in CI (FR-035) or rerun when a migration changes (SR-003).
- **Moderate:** a repeatable run on the test environment each release (SR-016, QR-016), or one structured session (QR-014).
- **Minor:** once this campaign; findings logged, not gated.

| #   | ID     | Why it matters                                    | Severity / likelihood | Why this likelihood                                                                                                      | Target quality level (strategy fit criterion)                                                                                          | Technique (strategy §5)      |
| --- | ------ | ------------------------------------------------- | --------------------- | ------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| 1   | FR-027 | **Safety:** two-person repair sign-off            | Critical / High       | The API has no worker field and no distinctness check (§2)                                                               | All pairwise rows pass; identical worker and supervisor → repository never called                                                      | Pairwise                     |
| 2   | FR-024 | **Security:** no cross-squadron writes            | Critical / Medium     | The checks exist, but no test has ever run them (§2)                                                                     | All decision-table rows pass; unauthorised principal → repository never called                                                         | Decision table               |
| 3   | SR-003 | **Integrity:** orphans break the export           | Major / Medium        | FKs exist in models and migrations, but tests run on SQLite, which ignores them, and the live DB can drift (strategy §6) | Every cross-table reference has an FK in the models, the migrations and live MySQL                                                     | Schema inspection            |
| 4   | FR-035 | **Regulatory:** the export replaces the paper log | Major / Low           | Only unusual days (0 or > 1 cable checks) are unhandled (strategy §6)                                                    | Both partitions pass: the exported cable-check cells hold the cable-check record's operator                                            | Equivalence partitioning     |
| 5   | SR-016 | **Viability:** outages lose launches              | Moderate / High       | Database outages on the hosted service are outside my control, and recovery has never been exercised                     | First successful health check ≤ 30 s after the DB returns, with no restart, in 20/20 runs                                              | Fault injection + timing     |
| 6   | QR-014 | **Viability:** it must be usable at the winch     | Moderate / High       | No usability test has been run, and iOS is out of scope (strategy §6)                                                    | A real driver signs the DI and cable check, logs 5 launches across both drums and adds a trainee, without help, in ≤ 60 s, in portrait | Usability testing            |
| 7   | QR-016 | **Viability:** slowness disrupts launches         | Moderate / Medium     | Nothing is timed today (strategy §5)                                                                                     | p95 ≤ 0.1 s for local actions and < 1 s for API actions; about 20 timings per action type                                              | Statistical + random testing |
| 8   | QR-017 | **Maintenance:** stale docs mislead               | Minor / Medium        | Some docs describe a target architecture, not the current one (strategy §6)                                              | Zero open mismatches on the checklist                                                                                                  | Checklist inspection         |

Unit and integration tests also stay under the existing CI gate of ≥ 80% line coverage (strategy §5).

## 2. How the test set evolves (TDD)

VikingWinch was built test-last, so the campaign starts from a baseline (commit `a8dcb15`, [results/baseline/](results/baseline/)): 94 backend tests at 84% coverage (branches included), and 234 frontend tests at 92.3% lines and 80.4% branches. `auth.py` is at 36% and `domain/launch/router.py` at 43%.

From here, each requirement's fit criterion (strategy §1) is written as a failing test before the code changes, the code is then fixed until it passes, and the red and green runs are saved under `results/`. Tracing the fit criteria into the code has already changed the plan:

1. **FR-027 is half implemented.** Only the UI keeps worker and supervisor distinct (`RepairsPanel.tsx:85`). `RepairCreate` has no worker field (`launch/schema.py:40–43`), and `POST /launches/repairs` (`launch/router.py:192–213`) only checks that the launch exists and the winch is authorised. The pairwise tests will fail first; the API checks are then added until they pass.
2. **FR-024 can't fail yet.** The test fixture injects `provider="test"` (`conftest.py:43–51`), and every `authorize_*` returns early for it (`auth.py:217, 234, 244`), so no router test has ever run authorisation. The strategy's fake principals therefore need a real provider, built by a principal factory, before the decision table can fail. FR-027's "principal is authorised" condition hits the same bypass.
3. **FR-035's partitions miss real inputs.** The strategy's two partitions leave out days with no cable check and days with more than one (strategy §6). Both become partitions once their expected export value is decided, because FR-035 doesn't say which operator to show.

Any requirement added later follows the same loop: fit criterion → failing test → fix → CI rerun on the PR.

## 3. Scaffolding and instrumentation

Scaffolding controls the inputs and isolates the code under test; instrumentation makes the result visible. Each row comes from the strategy's "Scaffolding & observability needed" column (§5).

| ID | Scaffolding | Instrumentation | Status |
|----|-------------|-----------------|--------|
| Unit and integration | In-memory SQLite, dummy env vars, dependency overrides (`conftest.py:5–53`) | Coverage report; CI fails below 80% (`backend-ci.yml`, `vite.config.ts`) | Exists; backend coverage now traces async code (F-11, [results/coverage-greenlet/](results/coverage-greenlet/)) |
| FR-024 | Fake principals with varied attributes, from a principal factory that uses a real provider (§2) | Mocked repository records call counts | Added: `as_principal` in `conftest.py`; `domain/launch/test_authz_fr024.py` |
| FR-027 | Fake principal authorisations (same factory); seeded database so the launch can be found. Six pairwise conditions (strategy §5) | Repository call count | Added: `domain/launch/test_repair_fr027.py`; 5 of 8 rows `xfail` until F-01 is fixed |
| FR-035 | Stubbed API clients that `exportLog` calls; `exceljs` mock that keeps written cells (`exportLog.test.ts:8–47`) | Generated cell values read back | Added: 4 partitions (P1–P4) in `exportLog.test.ts` |
| SR-003 | None | Script that lists every FK from the models, the migrations and live MySQL side by side, so the inspection can be checked | Added: `scripts/sr003_fk_report.py`, `domain/test_integrity_sr003.py`; live run on Railway `benchmarking` done 2026-12-04 ([report](results/sr003/fk-report-live.md)); fails only on F-07 |
| SR-016 | Railway test environment; driver script that takes the DB down, restores it and polls `/health` (`main.py:54`) every 0.5 s | Timestamped "database online" event and health-check responses | Added: `scripts/sr016_recovery.py` (MySQL stopped for 30 s through Railway's API; probe inside the API container; PID check for restarts). Run on benchmarking 2026-12-05: 20 of 20 pass, first 200 within 0.06 s of the database returning ([results](results/sr016/README.md)) |
| QR-016 | Driver that picks actions at random, weighted about 90% launch and the rest mainly DI signing (operational profile, strategy §5) | `performance.mark` / `measure` from click to visual response, written to a log | Added: Playwright driver `backend/perf/qr016.spec.ts`; the timer is injected by the driver (`perf/timing.ts`) instead of built into the app. Full runs on benchmarking done 2026-12-04, normal and throttled ([results](results/qr016/README.md)): p95 within the limit for every action in both |
| QR-014 | The beta deployment, logged in on a squadron-wide account (beta users have no accounts of their own) | Task sheet; stopwatch; record of questions asked and the driver's comments | Done: 1 session, 0 questions, 27 s |
| QR-017 | None | Checklist and findings log | Done: findings log per document, [results/docs-review.md](results/docs-review.md) |

**How much, and why.** FR-024, FR-027 and FR-035 already produce observable results (status codes, repository calls, cell values), so they need scaffolding to control their inputs, not new instrumentation. SR-016 and QR-016 need the most, because the running system records no timings. SR-003 and QR-017 are inspections, so their instrumentation is a record that lets someone else check the inspection.

## 4. How good the instrumentation is

| Weakness | Effect | Improvement |
|----------|--------|-------------|
| Fake principals are injected by a dependency override (strategy §6) | Building a principal from a real token is never tested | One integration test through `get_current_principal` with a signed test token. Done: `domain/auth/test_auth.py` |
| The `provider == "test"` bypass sits in production code (`auth.py:217, 234, 244`) | The factory works around it, but the checks keep a hidden exit | Delete the three early returns once the factory is in. Factory done; the early returns are still in place |
| The backend gate measures lines only (`.coveragerc` has no `branch` setting) | The four-part `if` at `auth.py:221` counts as covered after one test (strategy §5) | Not pursued this campaign; next time, `branch = True` and one decision-table row per sub-check. The FR-024 rows already exist (R2–R4) |
| Tests run on SQLite, which ignores FKs (strategy §6) | An orphan insert can't fail in the test suite, so SR-003 rests on inspection alone | `PRAGMA foreign_keys=ON` in `conftest.py`. Done |
| The `exceljs` mock creates any cell on demand (`exportLog.test.ts`) | A wrong cell address still passes FR-035 | One test that loads the real `.xltx` template and reads it back. Done: `exportLog.template.test.ts` |
| SR-016: the online time and the health checks could come from different clocks | Clock offset adds error near the 30 s limit | The driver polls both the DB and `/health` and timestamps both itself. Done: `scripts/sr016_recovery.py`, with the DB probe inside the API container |
| QR-016 is timed off-airfield (strategy §6) | Home Wi-Fi is faster than the airfield's mobile signal | One timing session at the airfield |

## 5. Lifecycle and risk

I use the **V-model** (Y&P ch 20). Its test levels are the ones the strategy already assigns: unit, integration, system and acceptance on the right-hand side, with review checking the left-hand artefacts.

| ID | V-model level (strategy) | When it can be tested | When it runs |
|----|--------------------------|-----------------------|--------------|
| FR-035 | Unit ↔ detailed design | During coding | Every PR (CI) |
| FR-024, FR-027 | Integration ↔ architectural design | During coding, once the principal factory exists | Every PR (CI) |
| SR-003 | Integration ↔ architectural design | Models and migrations during coding; live schema after deploying to the test environment | When a migration changes |
| SR-016, QR-016 | System ↔ system specification | After integration, on the Railway test environment | Each release |
| QR-014 | Acceptance ↔ requirements | Only once operational, with a real driver | Once this campaign |
| QR-017 | Review (left-hand side) | Any time: it checks documents, not running code | Once this campaign |

| Risk of this mapping | L / I | Mitigation |
|----------------------|-------|------------|
| The V assumes one pass, but VikingWinch ships in increments (PRs into `dev`), so system and acceptance results go stale | H / M | Unit and integration tests run in CI on every PR; SR-016 and QR-016 rerun each release |
| SR-016, QR-016 and QR-014 sit at the top right, so their faults surface last, and off-airfield | M / H | Run SR-016 and QR-016 on the test environment as soon as integration passes; one airfield session for QR-014 and QR-016 |
| One person writes both sides of the V, so a misreading of a requirement ends up in both the code and its test (strategy §6) | M / H | Tests come from the strategy's fit criteria and are written before reading the code; that is how the FR-027 gap was found |

## 6. Quality of the plan

**Omissions and vulnerabilities.**

- Only 8 requirements are covered, and I am both developer and tester.
- **FR-027:** pairwise covers pairs of conditions only, so a fault that needs three at once can pass (strategy §6).
- **FR-024:** the decision table is only as complete as its conditions; leave out `auth.py:236` and every rule built on it goes untested (strategy §6). It also covers only the routes I pick, so a new route without a check isn't caught.
- **SR-016:** 20 clean runs only show that recovery fails less than 15% of the time (strategy §6).
- **QR-016:** with about 20 timings, the slowest lies above the true p95 only 64% of the time (1 − 0.95²⁰), so a pass is weak evidence; 59 timings would make it 95%. Off-airfield timings are also optimistic.
- **QR-014:** one user, Android only, and only part of the workflow (strategy §6).
- **QR-017:** I review my own docs, and they can drift the day after (strategy §6).

**Adequacy.** Strong for FR-024, FR-027 and FR-035: their cases are deterministic and enumerated, the strategy's fit criteria are the oracles, and CI reruns them on every PR. Medium for SR-003: the inspection is one-off and needs access to the live schema. Weakest for SR-016, QR-016 and QR-014: small samples, off-airfield, one user. I accept these limits for about 40 hours of work; LO4 picks them up.

**Strengths.** Effort follows priority, every oracle is a fit criterion from the strategy, and tracing those criteria into the code found the FR-027 gap and the FR-024 bypass before any new test was written.
