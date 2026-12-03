# Test plan: priority, scaffolding and lifecycle

Covers the eight requirements selected in [test-strategy.md](test-strategy.md) from [system-requirements.md](../requirements/system-requirements.md). Code references are to commit `TODO-sha` on branch `142-test-requirements-based-test-campaign-instrumentation-and-ci-quality-gates`.

## 1. Priority

I scored each requirement on the ICAO Doc 9859 safety risk matrix: severity A (catastrophic) to E (negligible) × likelihood 5 (frequent) to 1 (extremely improbable), ranked by severity then likelihood. For non-safety requirements severity is the operational consequence; likelihood reflects the current code (FR-027 is 4 because its API has no check). Severity B gets at least two independent V&V techniques (redundancy, Y&P ch 3), and inspection precedes testing so faults surface earlier (Y&P ch 4).

| ID | Risk | Why it matters | Target quality level | Techniques | V level |
|------|---|-------------|----------------------|-------------|-------|
| FR-027 | 4B | **Safety:** two-person repair sign-off | Rejected at UI and API; invariant holds for 500 generated cases; ≥ 95% mutants killed | TDD API test, property test, inspection | Unit, integration |
| FR-024 | 3B | **Security:** no cross-squadron writes | All decision-table rows pass; every mutating route returns 403 to a foreign principal; ≥ 90% mutants killed | Decision table, property test, route sweep | Integration |
| SR-003 | 3C | **Integrity:** orphans break the export | Zero FK differences between models, migrations and live MySQL | Negative insert, schema diff | Integration; system |
| FR-035 | 2C | **Regulatory:** replaces the paper log | All partitions incl. 0 and > 1 cable checks; cells exist in the real template | Equivalence partitions, real-template test | Unit |
| SR-016 | 4D | **Viability:** outages lose launches | Recovery ≤ 30 s. 20/20 bounds failure < 13.9% (95%, exact binomial); < 5% needs 59/59 | Fault injection (Toxiproxy, Railway) | System |
| QR-014 | 4D | **Viability:** usable at the winch | A real driver completes the task unaided on 2 phones × 2 browsers | Think-aloud session | Acceptance (beta) |
| QR-016 | 3D | **Viability:** slowness disrupts launches | p95 ≤ 0.1 s UI, ≤ 1 s API; ≥ 59 samples per action so the max bounds p95 at 95%; launches ~90% of profile | Statistical timing | System; acceptance |
| QR-017 | 3E | **Maintenance:** stale docs mislead | Zero open checklist mismatches; external reviewer | Checklist inspection | Inspection |

## 2. How the test set evolved (TDD)

VikingWinch was built test-last, so I first recorded a baseline (commit `a8dcb15`, [results/baseline/](results/baseline/)): 94 backend tests at 84% lines, 234 frontend tests at 91.3% lines and 80.4% branches, with `auth.py` at 36% and `domain/launch/router.py` at 43%. Tracing requirements into code changed the plan three times:

1. **FR-027 is half implemented.** Only the UI keeps worker and supervisor distinct (`RepairsPanel.tsx:85`); `POST /launches/repairs` (`router.py:192–213`) has no worker field and no checks. I fixed it **test-first**: failing API test `TODO-sha`, then the check `TODO-sha`. Examples only cover cases I think of, so I added a property test.
2. **FR-024 was untestable.** The fixture injects `provider="test"` (`conftest.py:44–51`), and every `authorize_*` returns early for it (`auth.py:217, 234, 244`), so no router test had ever run authorisation. I added a principal factory with a real provider, and made the endpoint audit a test that walks `app.routes`.
3. **SR-003 could not fail.** SQLite ignores foreign keys unless the FK pragma is on. I enabled it, and moved the live MySQL check to system level as a schema diff.

## 3. Scaffolding and instrumentation

Scaffolding isolates the code under test; instrumentation makes the outcome observable.

| Item                                                                                   | Kind                       | Serves             | Status           |
| -------------------------------------------------------------------------------------- | -------------------------- | ------------------ | ---------------- |
| In-memory SQLite, dummy env vars, dependency overrides (`conftest.py:5–53`)            | Environment; stub          | All                | Existed          |
| Principal factory with real provider; FK pragma                                        | Stub; env.                 | FR-024/027; SR-003 | Added            |
| Hypothesis generators; route sweep calling every mutating route as a foreign principal | Driver                     | FR-024/027         | Planned          |
| `exceljs` mock holding cells for read-back; client stubs (`exportLog.test.ts:8–47`)    | Stub + observability       | FR-035             | Existed          |
| Alembic `compare_metadata` against live MySQL                                          | Driver + instrumentation   | SR-003             | Planned          |
| Toxiproxy between API and MySQL; driver cuts the DB and logs `/health` every 0.5 s     | Fault stub + driver        | SR-016             | Planned          |
| `performance.mark` timings to a log; structured log on every 403                       | Instrumentation            | QR-016, FR-024     | Planned          |
| CI coverage gates; mutation testing (mutmut, Stryker)                                  | Test-suite instrumentation | All; FR-024/027    | Existed; Planned |
| Review checklist; usability task sheet                                                 | Scaffolding                | QR-017, QR-014     | Planned          |

**How much, and why.** FR-024, FR-027 and FR-035 already have observable outputs (status codes, repository calls, cell values), so they needed scaffolding to control inputs and generators to widen them. SR-016 and QR-016 need the most, because the running system records no timing. Mutation testing instruments the tests themselves: coverage shows a line ran; a killed mutant shows a fault there would be caught.

## 4. How good the instrumentation is

| Weakness | Effect | Improvement |
|-----------------------|---------------------------|----------------------|
| `provider == "test"` bypass in production auth | Hid authorisation from all router tests; latent (`auth.py:69`) | Factory added; delete the bypass |
| 403 denials are not logged | FR-024 can't be monitored once live | Structured 403 log |
| Railway clocks the restore | Clock skew adds error at 30 s | Toxiproxy puts the fault on the driver's clock |
| `exceljs` mocked; SQLite not MySQL | Template cells and dialect differences unchecked | Real-template test; Compose MySQL in CI |
| Line-only coverage; frontend errors stay in `console.error` | `auth.py:221` looks covered after one test; field failures unseen | Branch coverage, mutation score; error beacon |

## 5. Lifecycle and risk

I use the **V-model** (Y&P ch 20), which pairs each specification level with its test level as my strategy does. §1's V-level column places each requirement; inspections check left-hand artefacts as they appear.

| Risk of this mapping | L / I | Mitigation |
|-----------------------------|----|-----------------------------|
| The V assumes one pass; VikingWinch ships in increments, so later-stage results go stale | H / M | Unit and integration on every PR; SR-016 and QR-016 re-run on each release |
| SR-016, QR-014, QR-016 sit bottom right, off-airfield, so faults surface late | M / H | Proxies: Toxiproxy in CI, reducer timings, emulator; one flying-day session |
| One person writes both sides of the V, so one misreading appears twice (as with FR-027) | M / H | Property invariants restate the requirement apart from my examples; external reviewer |

## 6. Quality of the plan

**Beyond the course.** Each addition closes a gap the course technique leaves:

| Technique (source) | Course-only version | Improvement |
|----------------------|---------------|--------------------------|
| Risk matrix (ICAO Doc 9859) | Ranking by judgement | Reproducible; sets technique count |
| Property tests (Hypothesis) | Only rows I write | Hundreds of cases; minimal failing input |
| Fitness function (Ford et al.) | One-off inspection | Route sweep checks new endpoints on every PR |
| Fault injection (Toxiproxy) | Manual DB restart | Repeatable, in CI, no clock skew |
| Binomial and order-statistic bounds | "About 20 samples" | Sample sizes derived from the claim |

**Omissions and vulnerabilities.** Only 8 requirements are covered, and I am both developer and tester. Toxiproxy fakes a lost connection, not every Railway failure. QR-014 has one participant and no iOS. Without production monitoring, QR-016 is never validated live. The risk scores are my judgement alone.

**Strengths and adequacy.** Effort follows a reproducible risk score, progress is measured against a baseline, and tracing found a missing safety check and a hidden authorisation bypass before any new test was written. Adequacy is strong for FR-024, FR-027 and FR-035 (deterministic, enumerated, mutation-checked), partial for SR-003 until the live diff runs, and weakest for SR-016, QR-014 and QR-016, which are not tested at the airfield. I accept these limits for 40 hours of work; LO4 picks them up.