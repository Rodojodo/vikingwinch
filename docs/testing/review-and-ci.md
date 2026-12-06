# Reviews, inspections and CI (LO5)

How reviews and inspections cover the gaps that testing leaves in [test-evaluation.md](test-evaluation.md), and the CI pipeline that runs the tests from [test-plan.md](test-plan.md) automatically. FR-024 (functional) and QR-016 (measurable) are analysed in detail, as in LO4. F-xx are findings in [results/test-log.md](results/test-log.md); G-xx are the LO4 gaps.

## 5.1 Reviews and inspections

### Techniques

| Technique | Applied to | Results |
|---|---|---|
| Checklist inspection of code (Y&P ch 18) | `backend/auth.py`, the launch routers, `LaunchPanel.tsx` | F-01–F-04 in the [test log](results/test-log.md); LaunchPanel below |
| Documentation review against the code (QR-017) | 11 docs: readme, Railway, auth, 2 ADRs, 6 diagrams and flows | [docs-review.md](results/docs-review.md): 54 doc mismatches fixed, 6 code/config problems open |
| PR review | Every PR into `dev` | I review the whole diff myself, and an AI agent reviews it as well |

PR review is by me and an AI agent only: VikingWinch has one developer, and no more are planned.

### Checklist

| # | Criterion | What it looks for |
|---|---|---|
| C1 | Every write path authorises | Each POST/PATCH/DELETE route calls an `authorize_*` check before it reaches a repository |
| C2 | Fail closed, no test-only paths | An unknown mode or provider is denied; production code has no branch that exists only for tests |
| C3 | Errors reach the user | Every failure is handled and shown to the operator, not only logged |

| Criterion | Issue found | Where | Status |
|---|---|---|---|
| C1 | `POST /launches/repairs` has no worker field and none of FR-027's checks (F-01) | `launch/router.py:192–213` | Open; strict `xfail` tests written first |
| C1 | `/launches/remarks` checks only the winch, so a repair posted as a remark skips FR-027 (F-02) | `WinchTab.tsx:169–175` | Accepted |
| C2 | `authorize_winch/operator/squadron` return early for `provider == "test"` (F-03) | `auth.py:217, 234, 244` | Open |
| C2 | `authorize_winch` checks the squadron only for `mode == "individual_operator"`; any other mode is allowed every winch (F-04) | `auth.py:219` | Open, latent |
| C3 | Launch, undo and burn failures are only written to the console; the operator sees nothing | `LaunchPanel.tsx:121–128` | Open (found in the [docs review](results/docs-review.md)) |

### FR-024 in detail (security: no cross-squadron writes)

Two gaps can't be closed by adding more tests:

- **Test-only branches.** Every router test ran with the `provider == "test"` principal, so every test went through the early return and passed whatever the authorisation code did. More tests built on the same fixture pass the same way. Inspection against C2 found the bypass by reading `auth.py` (F-03). Switching it back on afterwards made 9 of the 23 decision-table rules fail ([bypass-check](results/fr024/bypass-check.txt)).
- **Compound conditions.** The four-part `if` at `auth.py:221` counts as covered after one test (G3). Inspection reads each sub-check (operator missing, operator's squadron ≠ winch's, winch's squadron ≠ principal's) against FR-024's rule. Branch coverage in CI (5.2) is the automated partner to this.

### QR-016 in detail (timing: p95 ≤ 0.1 s local, < 1 s API)

Two gaps can't be closed by more timing runs:

- **Operational profile.** The 90% launch mix is my estimate from two years of winch driving, and only one weekend of real data exists (G6). More runs re-measure the same mix. The proposed review: other winch drivers check the mix against their own experience. Not done yet.
- **Pessimistic or optimistic UI.** A timing test measures the design it's given; it can't say whether the UI needs to wait for the API. A design review of `frontend-optimistic-launch-flow.md` against the code showed that launch recording waits for the API (F-08), so launch is timed as an API action (< 1 s), not a local one. Done; accepted.

## 5.2 CI pipeline design

### Current state

| Part | Trigger | What it does |
|---|---|---|
| `backend-ci.yml` | Every PR (path filter `backend/**`) | `coverage run -m pytest`, `coverage report --fail-under=80` (lines), `ruff check` |
| `frontend-ci.yml` | Every PR (path filter `vikingwinch-frontend/**`) | `tsc -b`, `oxlint`, `vitest run --coverage` with 80% lines, functions, branches and statements (`vite.config.ts`) |
| `prod-xfail-gate.yml` | Every PR into `prod` | `pytest --runxfail`, and no `.fails`/`.todo` in the frontend. Not yet a required check |
| `dev` ruleset | — | PR required, no direct push; both CI checks required, so a PR below 80% coverage can't merge |
| Railway | Every push | Redeploys on every push |

### Proposed pipeline

```mermaid
flowchart LR
    PR1[PR into dev] --> S1[Stage 1: every PR]
    S1 --> DEV[(dev)]
    DEV --> PR2[PR into prod]
    PR2 --> S2[Stage 2: release gate]
    S2 --> PROD[(prod)]
    PROD --> D[Railway production deploy]
```

| Stage | Job | New? | Blocks merge |
|---|---|---|---|
| 1: every PR into `dev` | Backend: pytest, line and **branch** coverage ≥ 80%, ruff, **import-linter** | Branch coverage, import-linter | Yes |
| | Backend on **MySQL**: `alembic upgrade head`, then the integration tests on a `mysql` service container | Yes | Yes |
| | Frontend: tsc, oxlint, Vitest with coverage ≥ 80% | No | Yes |
| | **CodeQL** (Python, TypeScript) and secret scanning with push protection | Yes | Yes |
| | PR review: mine and the AI agent's (5.1) | No | — |
| 2: every PR into `prod` | Everything in stage 1, plus **No expected failures** (required in a new `prod` ruleset) | Made required | Yes |
| | **SR-016** recovery driver and **QR-016** timing runs against Railway `benchmarking` | Yes | Yes |
| Deploy | Railway production deploys from `prod` only; `dev` never deploys. Manual staging and testing environments on Railway (as `benchmarking` already is) | Yes | — |

QR-014 (usability) and QR-017 (docs review) stay outside the pipeline: manual activities, run once per campaign.

### How I would build it

1. **import-linter.** Add `import-linter` to `requirements.txt` and a `lint-imports` step to `backend-ci.yml`. It fails today on 5 imports ([docs-review](results/docs-review.md) §2 #3), so fix them or list them in `ignore_imports` first.
2. **Branch coverage.** Set `branch = True` in `backend/.coveragerc`; `--fail-under=80` then applies to lines and branches combined.
3. **MySQL job.** A second job in `backend-ci.yml` with a `mysql:8` service. `conftest.py` hard-codes SQLite (`TEST_DATABASE_URL`, line 27), so read it from an environment variable instead, defaulting to SQLite for local runs.
4. **CodeQL and secret scanning.** Enable GitHub's default CodeQL setup and secret scanning with push protection; add the CodeQL check to the `dev` ruleset.
5. **`prod` ruleset.** PR required, and the stage 1 checks plus "No expected failures" required.
6. **System-test workflow.** A workflow on PRs into `prod` that runs `scripts/sr016_recovery.py` and `npm run perf:qr016` (and `:throttled` after beta). It needs a Railway token, an SSH key and a saved Clerk session for the benchmarking test user as repository secrets, with results uploaded as artifacts.
7. **Deploy.** Point the Railway production service at `prod`.

## 5.3 Testing in the pipeline

Fast, deterministic tests run on every PR; slow, environment-dependent ones run at release. This follows the lifecycle in [test-plan.md](test-plan.md): FR-024, FR-027 and FR-035 run on every PR, SR-016 and QR-016 at each release.

| Tests | Stage | Required level |
|---|---|---|
| Unit and integration, backend and frontend (FR-024, FR-027, FR-035, SR-003 inspection tests) | 1 | All pass; strict `xfail` rows allowed on `dev` (tests written first) |
| Same backend tests on MySQL, after `alembic upgrade head` | 1 | All pass; migrations apply cleanly |
| Coverage | 1 | ≥ 80% lines and ≥ 80% branches, both suites |
| Static checks: ruff, oxlint, tsc, import-linter, CodeQL | 1 | No errors; no broken import contract; no new CodeQL alert |
| Expected failures | 2 | 0 `xfail` rows; no `.fails`/`.todo` |
| SR-016 recovery | 2 | Beta: 20/20 runs pass. After beta: 59/59 |
| QR-016 timing | 2 | Beta: p95 within limit for each action, normal profile. After beta: 95% bound on p95 within limit for each action, normal and throttled profiles |

The after-beta levels are the LO4 production targets ([test-evaluation](test-evaluation.md) §4.2).

## 5.4 What the pipeline would catch

| Stage | Kind of issue | Example | How it shows up |
|---|---|---|---|
| import-linter | Imports that break the domain boundaries the architecture docs describe | 5 imports, e.g. `launch.router → day_log.repository` ([docs-review](results/docs-review.md) §2 #3) | `lint-imports` reports the independence contract as broken; the PR can't merge |
| No expected failures | Behaviour specified by a test but not built | F-01: 5 FR-027 rows are strict `xfail` until `/launches/repairs` is fixed ([fr027/ci-view](results/fr027/ci-view.txt)) | With `--runxfail` the 5 rows fail (200 instead of 422/403); the release into `prod` is blocked |
| MySQL service container | Differences between SQLite and production MySQL: foreign keys, migrations | F-10: once FKs were enforced, 30 of 94 tests failed on orphan seed data. F-07: `day_log.trainee` has no FK in the schema the migrations build | Tests that insert orphans fail; the F-07 rows run against the migrated schema, as production has it |
| Branch coverage | Branches or sub-conditions that only run one way | — | Coverage drops below 80%; the PR can't merge |
| CodeQL, secret scanning | Injection, unsafe patterns, committed keys (e.g. a Clerk secret) | — | Alert on the PR; a push containing a secret is refused |
| SR-016, QR-016 | Recovery and timing regressions | — | Driver summary shows a failed run or a bound over the limit; the release is blocked |
| Deploy from `prod` only | Untested code reaching users | — | Nothing on `dev` deploys |

### Evidence that it works

- **A clean PR goes green:** a no-change PR passes every gate, which shows there are no false alarms. Record the run and how long each job took.
- **Ruleset screenshots:** the required checks on `dev` and `prod`, which show that a red check really blocks the merge.

## Limitations

| Limitation | Consequence |
|---|---|
| Shared blind spots: I wrote the code, the tests and the docs, and the AI reviewer reads the same code without the domain knowledge (G1) | A misread requirement can pass my review, the AI review and the tests together |
| The gate environment isn't production: the prod gate runs on Railway `benchmarking` from GitHub's runners, not a phone at the airfield, and not the Azure path production will use (G2) | System tests can pass at release and still miss in real use |
| Suite strength unmeasured: no mutation testing in the pipeline (G3) | Green CI shows the tests ran the code, not that they would catch a fault in it |
