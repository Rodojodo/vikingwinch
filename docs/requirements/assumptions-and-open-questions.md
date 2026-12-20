# Assumptions, decisions and open questions

This register records what the requirements baseline takes as true, what the
product owner has decided, and what is still undecided. Requirement IDs refer to
[system-requirements.md](system-requirements.md). The requirements describe the
final feature-complete deployment, so the current code is the implementation
baseline, not proof that any requirement is met.

Question IDs are stable and never reused, so gaps in the sequence are expected.

Last updated: 2026-11-30

## 1. Assumptions

Each assumption is taken as true for this baseline. The "If false" column
records the consequence and the test or design change it would require.

| ID | Assumption | Source | If false |
|---|---|---|---|
| A-001 | The system under test is this repository: React/Vite client, FastAPI API, SQLAlchemy persistence, authentication integration, spreadsheet export and CI automation. External identity providers, the MySQL service, browsers and user devices are dependencies outside it. | README system boundary | Dependency failures would be misattributed to the system, and tests would have to own behaviour the system cannot control. |
| A-002 | A "day" is the UTC calendar date for the selected winch. Day queries use a start-inclusive, end-exclusive interval. | Repository behaviour; SR-009 | Records near midnight would be filed under the wrong day, and the boundary-test oracle for SR-009 and FR-023 would be wrong. |
| A-003 | Launch numbers are allocated per winch and per drum. A burn is a recorded launch event without a new launch number. | Repository behaviour; FR-018, FR-019 | The FR-018 oracle and the export continuation totals (FR-036) would be wrong. |
| A-004 | The API accepts repeated day-log entries; the normal sequence (DI, sign-on, cable check, finish) is guided by the UI. | Repository behaviour | No consequence for the assumption itself, but tests must cover both the UI sequence and direct-API sequences. Out-of-order API sequences are recorded as divergences, not defects, unless a requirement forbids them. |
| A-005 | Clerk honours its documented token and key-publication (JWKS) contracts. | FR-002, SR-001 | Tests using locally signed tokens would not detect provider-side changes. Provider unavailability must still surface as HTTP 503 (SR-001). |
| A-006 | The in-memory SQLite test database is representative of MySQL for single-connection application logic. | CR-003; `backend/conftest.py` | Behaviour that depends on MySQL, especially row locking for concurrent launch numbering (SR-004), is not verified by the default suite. Those tests must run against the docker-compose MySQL service. |
| A-007 | A normal operating day has up to 35 launches per winch. Only about one weekend of real beta usage data exists. | QR-005; beta operation | Performance tests based on this profile could under- or over-load the system. Results are stated against a synthetic workload, not production traffic. |
| A-008 | Conflicts between server records and offline records should not normally occur. | Q-017 | Administrator escalations could become frequent, and server-wins resolution could discard valid field data. Conflict frequency should be monitored once offline sync exists. |

## 2. Product decisions

Decisions made by the product owner. The consequences show where each decision
is encoded in the requirements.

| ID | Decision | Consequence in the requirements |
|---|---|---|
| Q-001/Q-002 | The requirements are product requirements, not coursework deliverables. Portfolio limits and artefact formats are not product requirements. | Sets the scope of the whole catalogue. |
| Q-003 | Requirements describe the final feature-complete deployment; gaps in the current implementation are expected. | Planned features appear as requirements; `traceability.md` marks them as not yet evidenced. |
| Q-004 | Clerk is the sole authentication provider in every environment. Microsoft accounts sign in through Clerk's Microsoft connection, and sign-up is invite-only. This supersedes the earlier decision that made Microsoft's own login library the production path (issue #143, 2026-12-04). | FR-002, CR-007 |
| Q-005 | Requirements are based on current functionality plus planned GitHub issues (section 5). | FR-043 to FR-065 |
| Q-006/Q-010 | Legal, safety, privacy, accessibility and security requirements suitable for defence use are included. UK GDPR and applicable MOD JSP controls form the baseline. | SR-010 to SR-015, QR-014. The exact JSP documents are open (Q-014). |
| Q-007 | The product is mobile-first across practical phone form factors, supports disconnected operation, and supports one device shared by several people through the day. | FR-037 to FR-040, SR-010, SR-011, QR-014 |
| Q-011 | Every pull request into the production branch needs approval from at least one human reviewer before merge. | QR-015 |
| Q-012 | Operators, instructors, examiners and administrators can administer day logs, winches, launches and operators. Squadron master data is out of scope. | FR-041, FR-042, SR-012, SR-013 |
| Q-015 | Offline records are kept until uploaded. If records are still pending at the end of the operational day, the last driver of the affected winch is notified. If they are still pending after one month, an administrator is notified. | FR-063, FR-064, SR-013. The notification channel is open (Q-025). |
| Q-016 | Role permissions are those defined in issues #125, #126, #130, #136 and #137. | FR-046, FR-051 to FR-061, SR-012. The role/action matrix is verified by tests, not by a further decision. |
| Q-017 | Server records are authoritative. Any synchronisation conflict is escalated to an administrator. | FR-040, SR-011. See A-008. |
| Q-018 | Launches missing from a lost or unavailable device are estimated from the day's aircraft logs as a rough count per winch, and are never presented as authoritative records. | FR-065. The estimation method is open (Q-026). |
| Q-019 | Release support covers mobile browsers on iPhone and Android phones in portrait orientation. Keyboard support is not required. | QR-014, CR-008. Conflicts with QR-009 (C-001). |
| Q-020 | "Slick" is measured using Nielsen Norman Group response-time limits: 0.1 s feels instantaneous, 1 s preserves flow, and 10 s is the upper limit of attention. Source: https://www.nngroup.com/articles/response-times-3-important-limits/ | QR-016; latency budgets set by Q-021. |
| Q-009 | The frontend and the backend must each achieve at least 80% line coverage, measured separately, with all tests passing. | QR-002, QR-003. The backend CI gate (`--fail-under=80`) enforces this; the frontend CI job has no coverage threshold yet. |
| Q-021 | All user actions must complete within 1 s at the 95th percentile. User actions that call the external STARS API must complete within 2 s at the 95th percentile. (Raised by requirements review, 2026-11-30: QR-004's 2 s API budget conflicted with QR-016's 1 s action budget.) | QR-016 carries both budgets; QR-004 is retired. |
| Q-022 | After the database becomes reachable again following an outage, the API shall serve requests successfully again within 30 s, without restarting the service. | New liveness requirement, the recovery counterpart to SR-008. With `Retry-After: 5`, a client retrying as instructed should succeed within about six retries. |
| — | STARS qualification scope is defined by issues #136 and #137. | FR-043 to FR-047, SR-012 |

## 3. Resolved conflicts

Conflicts found by reviewing the requirements against each other.

| ID | Found | Conflict | Resolution | Action |
|---|---|---|---|---|
| C-001 | Requirements review, 2026-11-30 | QR-009 requires keyboard-accessible controls, but Q-019 and QR-014 state keyboard support is not required. The usability checklist in `traceability.md` also checks keyboard access. | Q-019 is the more specific stakeholder decision and takes precedence. | Amend QR-009 to require touch-accessible controls; remove keyboard access from the `traceability.md` usability checklist. |

## 4. Open questions

These concern planned features outside the current test scope. They do not
block the current test campaign and are recorded so the gaps are visible.

| ID | Question | Why it matters |
|---|---|---|
| Q-014 | Which MOD JSP documents apply, and who is the responsible compliance authority? | SR-013 and SR-014 need a compliance review that cites exact controls rather than a generic JSP label. |
| Q-023 | If STARS is unreachable or a cached qualification is stale, are gated actions blocked (fail closed) or allowed on the cached state? How old may a cached state be? | Safety-relevant: FR-044 to FR-046 gate DI and sign-on, and `traceability.md` already lists stale-cache and API-failure test conditions with no defined expected result. |
| Q-024 | What role does `rolling_currency` play? | FR-043 fetches and caches it, but no gate in FR-044 to FR-046 uses it. |
| Q-025 | Through which channel are the FR-063 and FR-064 notifications sent (for example email, push or in-app), and what delivery guarantee applies? | Notifications cannot be tested without a channel and an expected delivery behaviour. |
| Q-026 | What source interface, matching rules and confidence calculation does the aircraft-log estimate use? | FR-065 cannot be tested until these are specified. |
| Q-027 | Which record types carry an hours value, and what does each value mean? (Issue #131.) | FR-062 depends on a documented hours model. |

## 5. GitHub issues used as requirement sources

Issue text is a source of planned behaviour, not evidence that the behaviour is
implemented.

| Issue | Requirement areas | Catalogue references |
|---:|---|---|
| #93 | Architecture diagrams, ADRs, state flow and transaction documentation | QR-017 to QR-019 |
| #100 | Root README, onboarding, module-boundary rules, glossary, ADR template | QR-017 to QR-019 |
| #124 | Formal requirements baseline for the final feature-complete deployment | All catalogue sections |
| #125 | Anonymous trainee progression logs, privacy, role permissions and audit | FR-055 to FR-057, SR-012 to SR-014 |
| #126 | Supervisor repair approval, authorisation states, audit and finish-day blocking | FR-051 to FR-054, SR-012, SR-013 |
| #127 | Toolkit-check state after sign-on and repair, persistence, duplicate prevention and export | FR-048 to FR-050 |
| #130 | Role-restricted sign-on and trainee assignment, enforced in UI and API | FR-058 to FR-061, SR-012 |
| #131 | Hours domain model, valid record types, migration, export and reporting | FR-062 (see Q-027) |
| #136 | Backend STARS client, qualification cache and API, C005/E004/C003 gates for DI and sign-on | FR-043 to FR-046, SR-012 |
| #137 | STARS status graphic and qualification-driven winch, DI and sign-on UI states | FR-043, FR-047, SR-012 |
