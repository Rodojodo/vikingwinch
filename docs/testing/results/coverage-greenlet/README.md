# Finding F-11: backend coverage under-reported async database code

Found 2026-12-04 while running the FR-024 decision table. Logged in [test-log.md](../test-log.md) as F-11.

## What happened

Coverage reported `auth.py` lines 216 and 219–223 as never run. Yet the FR-024 decision table runs them: 9 of its 23 rules fail when the principal factory switches back to the `provider == "test"` bypass ([fr024/bypass-check.txt](../fr024/bypass-check.txt)). The tests ran the code, so the measurement was wrong.

## Why

SQLAlchemy's async API (`AsyncSession`, used by every router) runs each database call on a **greenlet**, and coverage.py only traces greenlets when its `concurrency` setting asks it to. `backend/.coveragerc` had no such setting. So in every async handler or `authorize_*` function, coverage stopped recording after the first awaited query. The lines still ran and the tests still checked them, but coverage marked them as missed.

## Fix

One setting in `backend/.coveragerc` (test configuration only, no production code):

```ini
concurrency = greenlet, thread
```

The CI gate (`coverage report --fail-under=80` in `.github/workflows/backend-ci.yml`) is unchanged; it now measures what actually runs.

## Evidence

**Current tree, same tests, line coverage as CI measures it** ([before.txt](before.txt), [after.txt](after.txt)):

| File | Before | After |
|------|-------:|------:|
| `auth.py` | 70% | 82% |
| `domain/launch/router.py` | 32% | 91% |
| `domain/day_log/router.py` | 47% | 71% |
| `domain/winch/router.py` | 51% | 74% |
| `domain/operator/router.py` | 53% | 57% |
| `domain/squadron/router.py` | 92% | 100% |
| **Total** | **89%** | **94%** |

**Baseline commit `a8dcb15`, its own 94 tests, branches included** (the method of [baseline/backend-coverage.txt](../baseline/backend-coverage.txt), with greenlet tracing added: [baseline-a8dcb15-remeasured.txt](baseline-a8dcb15-remeasured.txt)):

| File | Recorded baseline | Re-measured |
|------|------------------:|------------:|
| `auth.py` | 36% | 39% |
| `domain/launch/router.py` | 43% | 78% |
| `domain/day_log/router.py` | 53% | 66% |
| `domain/winch/router.py` | 64% | 74% |
| **Total** | **84%** | **88%** |

## What it means for the test plan

- **`auth.py` at 36% (test-plan §2) was real.** Re-measured it is 39%. The authorisation lines (`auth.py:219–223, 236–240`) really never ran, because the `provider == "test"` bypass returns first (F-03). The argument in §2 that FR-024 "can't fail yet" still holds.
- **`domain/launch/router.py` at 43% was mostly an artefact.** The baseline tests already ran 78% of it. Use 78% when comparing the campaign against the baseline.
- The baseline files in `baseline/` are kept exactly as recorded. This note is the correction.
- Test-plan §4 ("How good the instrumentation is") has no row for this weakness yet.

## How to check it yourself

```sh
cd backend
coverage run -m pytest && coverage report -m        # with the setting
# remove the concurrency line from .coveragerc and rerun to see the old numbers
```
