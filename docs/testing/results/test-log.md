# Test log: campaign #142

Chronological log of test activities, the issues they found, and how each was resolved. Requirement IDs refer to [system-requirements.md](../../requirements/system-requirements.md). The plan is in [test-plan.md](../test-plan.md).

Status key: **Fixed** (code changed, test passes), **Accepted** (known limitation, reason given), **Open** (raised, not fixed in this campaign).

## Findings

| ID | Date | Req | Found by | Issue | Status | Resolution / evidence |
|----|------|-----|----------|-------|--------|-----------------------|
| F-01 | 2026-12-03 | FR-027 | Tracing requirement to code | `POST /launches/repairs` (`launch/router.py:192–213`) has no worker field and no checks: worker = supervisor, blank text and foreign operators are all accepted. | Open | Phase 3 (TDD). |
| F-02 | 2026-12-03 | FR-027 | Tracing UI to API | The Repairs tab never calls `/launches/repairs`. It posts `Repair: X \| Worker: W \| Sup: S` as remark text to `/launches/remarks` (`WinchTab.tsx:169–175`), which checks only the winch. A client can therefore store a repair with worker = supervisor through the API. | Accepted | Product decision: fix `/launches/repairs` only. The UI still blocks worker = supervisor (`RepairsPanel.tsx:85`). Recorded as a limitation in test-plan §6. |
| F-03 | 2026-12-03 | FR-024 | Inspection of `auth.py` | `authorize_winch/operator/squadron` return early when `principal.provider == "test"` (`auth.py:217, 234, 244`), and the conftest override injects that provider, so no router test ever ran authorisation. | Open | Phase 1: delete the bypass. |
| F-04 | 2026-12-03 | FR-024 | Inspection of `auth.py` | `authorize_winch` checks squadron only `if principal.mode == "individual_operator"` (`auth.py:219`); any other mode is authorised for every winch (fail open). Only that mode is issued today, so the fault is latent. | Open | Phase 1: fail closed, test first. |
| F-05 | 2026-12-03 | FR-025 | Tracing remarks flow | Remarks are duplicated: `WinchTab.addRemark` sends `old \| new`, and `add_remark_to_launch` appends it to the stored value, giving `old, old \| new`. | Open | Outside the 8 selected requirements; raise an issue. |
| F-06 | 2026-12-03 | FR-027, FR-034 | Comparing backend and export | The backend repair text `Repair: X S_id: Y` does not match the export's parser `Repair: … \| Worker: … \| Sup: …` (`exportLog.ts`), so repairs stored through `/launches/repairs` would not reach the repairs/supervisor columns. | Open | Phase 3 writes the format the export parses. |
| F-07 | 2026-12-03 | SR-003 | Model inspection | `day_log.trainee` is `String(20)` with no foreign key, so a day log can name a trainee who is not an operator. Models, migrations and the live DB agree, so a schema diff cannot see this. | Open | Phase 4 documents it with a strict `xfail`; FK migration left for a follow-up issue. |
| F-08 | 2026-12-03 | QR-016 | Reading `frontend-optimistic-launch-flow.md` | Launch recording is pessimistic (the UI waits for the API), so a launch is an API-class action (≤ 1 s), not a local one (≤ 0.1 s). | Accepted | The QR-016 timing classes are set accordingly. |
| F-09 | 2026-12-03 | — | Config review | `pyproject.toml` `testpaths` lists `tests`, which does not exist. Harmless today. | Open | Note only. |
| F-10 | 2026-12-03 | SR-003 | FK pragma on (Phase 0) | With `PRAGMA foreign_keys=ON`, 30 of 94 existing tests failed: their seed data held orphan squadron/winch/operator references, a state MySQL would reject. Two of them (`test_get_*_from_sqn_no_squadron`) tested a state that cannot exist under FKs. Two others seeded winch 2 but wrote launches to winch 1. | Fixed | Seed data now creates real parents (`conftest.py` `Seeder`, `parent_rows`, `operator_rows`). The two impossible-state tests now assert the orphan insert raises `IntegrityError`. 94/94 pass. |

## Test activities

| Date | Phase | Activity | Result | Evidence |
|------|-------|----------|--------|----------|
| 2026-11-30 | Baseline | Full backend and frontend suites before the campaign | 94 backend (84%), 234 frontend (91.3% lines) | [baseline/](baseline/) |
| 2026-12-03 | 0 | FK pragma, principal factory, seed helpers; existing suite rerun | 94/94 pass after the F-10 fixes; 84% (now branch-inclusive) | `backend/conftest.py` |
