# Test report: techniques, adequacy and results (LO3)

Covers the 8 requirements in [testing-strategy.md](testing-strategy.md), as planned in [test-plan.md](test-plan.md) (scaffolding and instrumentation: §3). Every activity and finding (F-xx) is in [results/test-log.md](results/test-log.md).

## 3.1 Techniques: planned vs implemented

| ID (level)           | Planned (strategy §5)                                | Implemented                                                                                                                                          | Why it fits (strategy §5)                                                                                                            |
| -------------------- | ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| FR-024 (integration) | Decision table                                       | [23 rules](../../backend/domain/launch/test_authz_fr024.py) over create (9), correction (9) and delete (5), through the API                          | Principal attributes vary greatly, and there are several distinct ways to fail authorisation, so one EP representative is not enough |
| FR-027 (integration) | Pairwise, 6 conditions                               | [8 rows](../../backend/domain/launch/test_repair_fr027.py) plus a test asserting every pair is covered; written test-first, red run saved            | Every pair of conditions in 8 tests instead of 64                                                                                    |
| FR-035 (unit)        | Equivalence partitioning, 2 partitions               | [4 partitions](../../vikingwinch-frontend/src/app/utils/exportLog.test.ts) (P1–P4) plus a test on the real `.xltx` template                          | Two classes of day log; no boundaries, so BVA rejected                                                                               |
| SR-003 (integration) | Schema inspection                                    | [FK checks](../../backend/domain/test_integrity_sr003.py) on models and migrations, live MySQL via `scripts/sr003_fk_report.py`, orphan-insert tests | If every reference is an FK, the database itself rejects orphans                                                                     |
| SR-016 (system)      | Fault injection + timing, 20 runs                    | [Driver](../../backend/scripts/sr016_recovery.py) stops MySQL for 30 s via Railway's API and polls `/health` every 0.5 s; 20 runs                    | A single controlled fault, so chaos engineering rejected; restarting the API by hand would not test reconnection                     |
| QR-016 (system)      | Statistical + random testing, ~20 timings per action | [Playwright driver](../../backend/perf/qr016.spec.ts) picking actions by the operational profile; ≥ 59 timings per action                            | Weighted by the operational profile; one timed run can pass by luck                                                                  |
| All unit/integration | Line coverage ≥ 80%, CI-gated                        | Both suites measured                                                                                                                                 | The strategy's adequacy criterion for this scope                                                                                     |
| QR-014 (acceptance)  | Usability test                                       | One winch driver, new to the app, unaided on the beta: DI and cable check for winch 101, 5 launches (2 + 3 across the drums), add a trainee; questions and time recorded   | Only a real user shows whether the UI is usable; automated end-to-end tests show the buttons work, not that it is usable             |
| QR-017 (review)      | Checklist inspection                                 | Every checkable claim in 11 docs (readme, Railway, auth, 2 ADRs, 6 diagrams/flows) compared with the code, config and CI; mismatches fixed in place; claims outside the repository confirmed by me as owner | Only a person can judge whether a doc describes the code; dependency analysis checks imports only |

Deviations from strategy §5:
- **FR-035:** P1/P2 split day logs by whether the cable-check and finish-day operators match. P3 (no cable check) and P4 (more than one) are the inputs strategy §6 says the 2 partitions miss.
- **QR-016:** 5 actions timed, not 2: each pick is a launch with probability 0.9, otherwise a new day (untimed reset, then retrieve, sign DI, sign on, cable check). A throttled profile was added. ≥ 59 timings, not ~20: at 59 the slowest lies above the true p95 with 95% confidence, at 20 only 64% (test-plan §6).
- **FR-024:** a [signed-token test](../../backend/domain/auth/test_auth.py) through `get_current_principal`, because the fake principals skip token handling (strategy §6).
- **QR-017:** findings were logged per document, not as a claim-by-claim checklist, so claims judged to match aren't recorded. `docs/testing/`, `docs/requirements/` were out of scope.
- **Fault-detection checks:** 2 seeded faults in `exportLog.ts` to show the partitions can fail, and the FR-024 rules rerun with the `provider == "test"` bypass on to show which rules it hides (F-03).

## 3.2 Adequacy criteria

| Method | Adequacy criterion | What meeting it shows | Where it is optimistic or can miss faults |
|---|---|---|---|
| Decision table | Every rule has a test | Every relevant principal combination is checked (strategy §5) | Only as complete as its conditions: principal mode is left out (strategy §6, F-04) |
| Pairwise | Every pair of the 6 condition values is in a row (asserted by a test) | Every pair of FR-027 conditions is checked (strategy §5) | Misses faults needing 3 conditions; in the all-invalid row the first failing check hides the rest (strategy §6) |
| Equivalence partitioning | Every partition has a test | Every class of day log is exercised | P4 pins "first returned", but the query has no `ORDER BY` (F-12) |
| Schema inspection | All 7 references checked in models, migrations and live MySQL | No listed reference goes unchecked; FKs make the database reject orphans (strategy §5) | Strategy §6's two gaps were addressed (live check; FK pragma on, F-10), but comparing the 3 sources cannot reveal a reference missing from all of them (F-07) |
| Fault injection | 20 runs | 20/20 ⇒ failure rate < 15% at 95% confidence (strategy §5) | A 1-in-30 failure would still pass 20 runs about half the time (strategy §6); only a clean stop is tested ([sr016](results/sr016/README.md)) |
| Statistical timing | ≥ 59 timings per action; p95 and its 95% upper bound (binomial order statistic) | Repeated timings, so one lucky run cannot pass (strategy §5); the bound is at or above the true p95 with 95% confidence | Off-airfield, so optimistic (strategy §6); emulated phone ([qr016](results/qr016/README.md)); throttling adds 150 ms on top of the real network, so slightly pessimistic (F-13) |
| Usability test | The whole task attempted unaided and timed | The core workflow can be done in portrait without help, within 60 s | One user; login, remarks, repairs, finish day and export untested (strategy §6) |
| Seeded faults | Each seeded fault fails at least one test | Test strength beyond line coverage (strategy §5 risk) | 2 guessed faults, which may not mimic real ones, so no estimate of remaining faults (strategy §5) |
| Inspection | Every checkable claim in the 11 in-scope docs compared with code, config and CI | No known mismatch remains in those docs | Matching claims aren't recorded, so the review can't be rechecked; I wrote the docs I reviewed (strategy §6); a one-off snapshot; 2 claims can't be checked from code |
| Line coverage | ≥ 80% lines in both suites, frontend also ≥ 80% branches; CI blocks merging below | ≥ 80% of measured lines ran; the backend figure includes test files | A compound `if` (`auth.py:221`) counts after one test (strategy §5); async code was under-counted until F-11 |

## 3.3 Results

| ID | Result | Findings | Evidence |
|---|---|---|---|
| FR-024 | 23/23 rules pass; signed-token test 2/2 | F-03, F-04 | [fr024/](results/fr024/) |
| FR-027 | 3 of 8 rows pass, 5 strict `xfail`; pair check passes | F-01, F-02, F-06 | [fr027/](results/fr027/) |
| FR-035 | 10/10 pass (P1–P4, template test, 5 existing) | F-12 | [fr035/](results/fr035/) |
| SR-003 | 24 pass, 2 strict `xfail`; live schema matches models and migrations | F-07, F-10 | [sr003/](results/sr003/) |
| SR-016 | 20/20 runs pass | F-15, F-16 | [sr016/](results/sr016/README.md) |
| QR-016 | 775 timings (normal), 677 (throttled), none unanswered; every p95 within its limit | F-08, F-13, F-14 | [qr016/](results/qr016/README.md) |
| QR-014 | Task completed: 0 questions, 27 s | None | [test-log](results/test-log.md) |
| QR-017 | 54 mismatches across 11 docs, all fixed; 6 code/config problems and 2 unverifiable claims listed | Logged in docs-review | [docs-review](results/docs-review.md) |
| Suites | 4 Dec: backend 94 → 147 passed + 7 `xfail`, frontend 234 → 239 passed. 5 Dec: backend 182 passed + 7 `xfail` (test-log) | F-09, F-11 | [baseline/](results/baseline/), [campaign/](results/campaign/) |

**Yield:** 16 findings: 9 from inspecting or tracing code and docs (F-01–F-09), 7 from writing, running or reading tests (F-10–F-16). 5 are fixed, all in test code, test config or drivers; 2 are accepted; 9 are open (8 in production code, F-09 in test config). The QR-017 review's 54 doc mismatches (fixed) and 6 code/config problems (open) are logged in [docs-review](results/docs-review.md), not as F-xx.

## 3.4 Evaluation of the results

| Criterion | Result | Met |
|---|---|---|
| Decision-table rules | 23/23 pass; with the bypass on, 9 fail (F-03) | Yes |
| Pair coverage | All pairs covered; 5 of 8 rows `xfail` (F-01) | Pairs yes; FR-027 no |
| Partitions | 4/4 pass | Yes |
| FK inspection | 7/7 checked; 6 are FKs, `day_log.trainee` is missing in all 3 sources (F-07) | Checked yes; SR-003 no |
| Recovery, 20 runs | 20/20; first 200 ≤ 0.06 s after the probe saw the database back (probe every 0.5 s; limit 30 s); 1298/1298 outage requests got the 503, after up to 18.6 s (F-15) | Yes |
| p95 timing | All 5 actions within limit in both profiles; highest 985 ms (limit < 1000) | Yes |
| 95% bound on p95 | Within limit except Sign on to winch, throttled: 1064 ms | 9 of 10 |
| Usability task | 0 questions; 27 s (limit 60 s) | Yes |
| Seeded faults | M1 fails P2, P4 and the template test; M2 fails P4 | 2 of 2 |
| Doc mismatches | 54 found, 54 fixed, 0 open; 2 claims unverifiable from code | Yes |
| Line coverage | Backend 94%, or 85.7% excluding `test_*.py` and `conftest.py` (computed from campaign/backend.txt); before the F-11 fix, same tests: 89% and 74.7% ([coverage-greenlet](results/coverage-greenlet/README.md)). Frontend 92.8% lines, 80.6% branches. No backend coverage is recorded after 4 Dec | Yes |

Completeness:
- Results exist for all 8 requirements.
- Neither check made P1, P3 or the other 14 FR-024 rules fail ([fault-check](results/fr035/fault-check.txt), [bypass-check](results/fr024/bypass-check.txt)).
