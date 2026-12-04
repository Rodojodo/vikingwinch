# Viking Winch system requirements

This is a testable requirements catalogue for the Viking Winch Log Keeper.
Requirement IDs are stable references for test cases, coverage reports, review
findings, and the coursework portfolio.

## 1. Functional requirements

### 1.1 Identity, access, and context

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-001 | Must | The application shall require an authenticated user before displaying or modifying operational data. | An unauthenticated API request receives HTTP 401 and the client presents the login flow. |
| FR-002 | Must | Clerk shall be the sole authentication provider. Microsoft accounts shall be supported through Clerk's Microsoft connection. Sign-up shall be by invitation only. | Only the Clerk sign-in is offered. Users signing in with email, or with Microsoft through Clerk, receive an access token and the operator/squadron context from their invitation. An uninvited user cannot create an account. |
| FR-003 | Must | The application shall resolve the authenticated user's squadron and prevent access to another squadron's data. | A principal requesting another squadron is rejected with HTTP 403 and no data is returned. |
| FR-004 | Must | The application shall resolve the active operator identity and use it when recording activity unless an explicitly permitted trainee/launcher identity is selected. | Stored records contain the selected service number and it belongs to the authorized squadron. |
| FR-005 | Must | The user shall be able to select an available winch belonging to the authorized squadron. | The winch selector lists only authorized winches; selecting one opens its day workflow. |
| FR-006 | Should | The user shall be able to open multiple winch tabs without opening the same winch twice. | A selected winch is not offered as another tab's available selection, while tabs remain independently navigable. |

### 1.2 Daily inspection and brought-forward data

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-007 | Must | Before a winch is signed on for the day, the application shall require a Daily Inspection (DI). | A winch with no DI opens the inspection view and cannot proceed through the normal UI to sign-on. |
| FR-008 | Must | The DI shall record the operator, winch, squadron, and timestamp. The beta also records left and right drum as it is not the SSoT | A successful DI creates a `di` day-log record with those associations and the entered hours. |
| FR-009 | Must | The inspection form shall accept non-negative integer drum totals and a non-negative numeric hours reading. | Invalid characters/negative values are rejected by the client and invalid API payloads are rejected. |
| FR-010 | Should | The application shall retrieve the latest brought-forward left/right launch numbers and most recent winch hours from the server. | Retrieval populates the inspection form and missing values are reported to the user. |
| FR-011 | Must | If the entered drum total differs from brought-forward data, the application shall identify the difference and allow a correction to be submitted. | Only changed drum values are sent as corrections; each correction is associated with the authorized winch and DI. |
| FR-012 | Must | A launch correction shall require a same-day DI, at least one drum value, and non-negative values within the supported integer range. | Invalid or out-of-sequence correction requests receive a clear 4xx response and create no partial correction set. |

### 1.3 Sign-on and trainee recording

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-013 | Must | After DI, the operator shall be able to sign on to the selected winch. | A `sign_on` record is stored with operator, winch, squadron, timestamp, and optional trainee. |
| FR-014 | Should | The operator shall be able to select an optional trainee from operators in the same squadron. | The current operator is not offered as trainee and the selected trainee is persisted in the sign-on record. |
| FR-015 | Should | On reload, the application shall restore the latest sign-on and trainee state for the selected winch and day. | Existing day logs determine the displayed current operator/trainee and next workflow view. |
| FR-016 | Should | The launch workflow shall support selecting an active trainee/launcher where the UI exposes that operation. | A launch recorded for the active trainee stores that service number while remaining authorized to the squadron. |

### 1.4 Launch recording and correction

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-017 | Must | The user shall be able to record a launch on the left or right drum. | The API creates a launch with the selected drum, operator, winch, squadron, and UTC timestamp. |
| FR-018 | Must | Numbered launches shall increment independently for each drum, starting at one when no previous numbered launch exists. | Consecutive non-burn launches on one drum have consecutive numbers and do not change the other drum's sequence. |
| FR-019 | Should | The user shall be able to record a burn launch. | A burn is stored as a launch event without allocating a new numbered launch. |
| FR-020 | Must | A cable check shall be signed before the application permits launches to be recorded for the day. | Launch attempts before a same-day cable check receive HTTP 400; after the check, launch controls are enabled. |
| FR-021 | Must | Launches shall be rejected after the day has been finished. | A launch or correction after a same-day `finish_day` record receives HTTP 400 and does not alter data. |
| FR-022 | Should | The user shall be able to undo the most recent launch on a selected drum. | The corresponding launch is deleted after authorization and the client removes it from the displayed history. |
| FR-023 | Must | Launch history shall be retrievable by winch and calendar day in chronological record order. | The response contains only records for the requested winch and half-open day interval. |
| FR-024 | Must | Launch creation, deletion, and correction shall be authorized against the authenticated principal and selected winch. | Cross-squadron or unauthorized-winch operations receive HTTP 403 and preserve existing records. |

### 1.5 Remarks, repairs, and finish-day workflow

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-025 | Should | The user shall be able to append a free-text remark to the latest launch on a selected drum. | A non-empty remark is appended to the selected launch and remains visible after reload. |
| FR-026 | Should | The user shall be able to record a repair against the latest launch on a selected drum. | Repair text, worker identity, and supervisor identity are stored in the launch remarks. |
| FR-027 | Must | A repair shall require a launch, non-empty repair text, distinct worker and supervisor identities, and operators from the authorized squadron. | The UI prevents incomplete submissions and the API rejects unauthorized or missing target records. |
| FR-028 | Should | The UI shall prevent ordinary remarks from being entered through the repair workflow and direct repair-like text to the repair workflow. | A remark beginning with “repair” is rejected by the remarks panel with an explanatory message. |
| FR-029 | Must | The operator shall be able to finish the day by recording a stop-hours reading greater than the DI hours reading. | The finish action is disabled or rejected unless the value is numeric and strictly greater than DI hours. |
| FR-030 | Must | Finishing the day shall create a `finish_day` record and transition the selected winch to a closed/day-finished state. | The day-finished state is restored on reload and further launches/corrections are rejected. |

### 1.6 Retrieval, status, and export

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-031 | Must | The API shall expose winch details and squadron winch lists/statuses. | Authorized requests return winch identity/registration and one status per available winch. |
| FR-032 | Must | Winch status shall distinguish default, DI complete, in use, and day finished based on that day's logs. | Status precedence is `day_finished`, then `in_use`, then `di_complete`, then `default`. |
| FR-033 | Should | The user shall be able to retrieve the complete selected winch day data, including day logs, launches, and cable-check state. | The response contains all three data groups for the requested winch/day. |
| FR-034 | Should | The user shall be able to export the selected day's log as an Excel workbook. | The downloaded workbook contains winch/squadron/date, brought-forward totals, DI/finish/cable-check identities, launches, operators, remarks, repairs, and supervisor data. |
| FR-035 | Must | Exported cable-check identity shall come from the cable-check day-log record, not the finish-day submitter. | A fixture with different finish-day and cable-check operators exports the cable-check operator in the cable-check cells. |
| FR-036 | Should | Export shall support the available workbook sheets for days exceeding the first sheet's launch capacity. | Launches are placed in the correct sheet/row layout up to the available template capacity, with continuation totals carried forward. |
| FR-037 | Must | The final deployment shall support offline-first operation on supported mobile devices. | After a successful initial data/context load, the core day workflow remains usable without network connectivity and records are queued locally. |
| FR-038 | Must | A shared device shall support different authorized people signing on throughout the day without exposing one person's session or queued records to another. | Switching operator context requires authentication/authorization and queued records retain their original operator identity. |
| FR-039 | Must | The client shall synchronize queued offline records to the server when connectivity returns. | Queued records upload exactly once or are safely deduplicated, successful records become server-confirmed, and failures remain visible for retry. |
| FR-040 | Must | Synchronization shall treat authoritative server records as the source of truth and shall escalate any conflict to an administrator. | Local data is not silently preferred; conflicting records are preserved for investigation, the server state wins, and an administrator is notified. |
| FR-041 | Should | The system shall provide authorized administration of operators, winches, launches, and day logs for operators, instructors, examiners, and administrators. | Role-based screens and API operations allow permitted CRUD/administrative actions and reject unauthorized role/resource combinations. |
| FR-042 | Must | Administrative changes to operational records shall be auditable. | Each change records actor, time, affected resource, action, and before/after or reason data sufficient for investigation. |
| FR-063 | Must | If offline records have not synchronized by the end of the operational day, the system shall notify the person who last drove the affected winch. | The notification identifies the affected device/winch, record count, last successful synchronization, and recovery action. |
| FR-064 | Must | If offline records remain unsynchronized for one month, the system shall notify an administrator. | An administrator receives an escalation containing the affected device/winch, records, timestamps, and synchronization history. |
| FR-065 | Should | If a device is lost or its local queue is unavailable, the system shall estimate the day's missing launch activity from aircraft logs for the affected winch or winches. | An authorized user can view the estimate, its source aircraft-log data, assumptions, and confidence/limitations; the estimate is not presented as authoritative winch records. |
| FR-043 | Must | The system shall retrieve and cache each authenticated operator's STARS qualification and currency states. | An `operator_qualifications` record stores `c005_operator`, `e004_instructor`, `c003_examiner`, and `rolling_currency`; `GET /operators/me/qualifications` exposes the cached states and `POST /operators/me/qualifications/refresh` refreshes them. States include green, amber, blue, red, and nil. |
| FR-044 | Must | STARS qualification gates shall be enforced server-side for Daily Inspection, sign-on, and launch operations. | Requests from users without the required valid qualification are rejected regardless of client behaviour. |
| FR-045 | Must | C005 green or amber status shall be required for solo Daily Inspection. | A solo DI is permitted only for a user with a valid C005 state; the denial is explicit and auditable. |
| FR-046 | Must | Valid E004/C003 green or amber status shall control sign-on with a trainee. | Sign-on and trainee assignment enforce the applicable instructor/examiner qualification rule. |
| FR-047 | Must | The frontend shall display qualification status and clearly explain blocked STARS-gated actions. | A Stars Status Graphic shows active normal, teacher, and examiner qualifications using the issue-defined tractor, graduation-cap, and monocle indicators; unavailable actions have an actionable explanation. |
| FR-048 | Must | A toolkit check shall be formally signed after sign-on and again after each repair requiring a new check. | The sign-on control changes to a toolkit-check action, the sign-off records user/time/context, and duplicate sign-offs are rejected. |
| FR-049 | Must | The system shall prevent operations that require a toolkit check until the check has been signed. | The pending-check state is enforced in both UI and API and is restored after reload/offline synchronization. |
| FR-050 | Must | All toolkit checks shall be included in exported operational logs using a defined day-log type or equivalent record. | Export contains every toolkit-check sign-off with the correct operator, timestamp, and context. |
| FR-051 | Must | A repair requiring authorization shall create a pending supervisor-approval task. | The task is visible to an authorized supervisor and has pending, approved, and rejected states. |
| FR-052 | Must | Only an authenticated supervisor or explicitly authorized role shall approve or reject a repair. | Unauthorized UI and API approval attempts are rejected and do not change repair state. |
| FR-053 | Must | Repair approval shall record the approving identity, timestamp, decision, and any reason. | The repair and audit record contain complete approval evidence. |
| FR-054 | Must | The system shall prevent day completion while required repair approvals remain pending. | Finish-day attempts are blocked until all required approvals are resolved. |
| FR-055 | Should | The system shall provide anonymous trainee-information logs for progression, observations, milestones, and development areas. | Authorized users can create multiple entries without naming or exposing the trainee through the normal workflow. |
| FR-056 | Must | Anonymous trainee-information logs shall not be linkable to a named trainee through the standard UI or ordinary API response. | Privacy tests cannot recover a trainee identity from anonymous records or list/detail responses. |
| FR-057 | Must | Trainee-information logs shall enforce role-based access and audit updates. | Permissions distinguish operators, instructors, and examiners as defined by the role matrix, and changes are auditable. |
| FR-058 | Must | Normal operators shall not independently perform sign-on actions that require instructor/examiner authorization. | Restricted sign-on requests are rejected server-side and the UI gives clear feedback. |
| FR-059 | Must | Instructors and examiners shall be able to add or assign trainees where authorized. | Valid instructor/examiner actions succeed; trainee and ordinary-operator equivalents are rejected. |
| FR-060 | Must | Trainees shall not sign onto a winch independently. | A trainee-only principal cannot create a permitted sign-on through UI or direct API access. |
| FR-061 | Must | Mixed-role users shall receive the union of explicitly granted permissions without bypassing server-side role checks. | Permission decisions are deterministic and covered by a role/action matrix. |
| FR-062 | Must | Hours data shall have a documented domain meaning and may only be recorded against the operation types to which it applies. | Schema, validation, migration, export, and reporting tests reject irrelevant hours values and preserve historical meaning. |

## 2. Safety, security, and data-integrity requirements

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| SR-001 | Must | Every operational API route shall require a bearer token and validate signature, issuer, audience, expiry, and required claims. | Missing, malformed, expired, unknown-issuer, invalid-audience, and invalid-signature tokens are rejected with 401; unavailable provider configuration/keys is reported as 503. |
| SR-002 | Must | A principal shall not read or mutate another squadron's winches, operators, day logs, launches, or exports. | Negative authorization tests cover every resource family and return 403 without leakage. |
| SR-003 | Must | Day-log and launch records shall reference existing squadron, winch, and operator entities. | Database foreign keys and API authorization prevent orphan or cross-squadron records. |
| SR-004 | Must | Launch numbering shall remain consistent under concurrent writes to the same winch and drum. | Concurrent creation tests do not produce duplicate numbered launches for one winch/drum. |
| SR-005 | Must | Mutating operations shall be atomic. | If a correction set or associated validation fails, no incomplete mutation is committed. |
| SR-006 | Must | A finished day shall be immutable with respect to new launches and corrections. | Rejected post-finish requests leave the database and client state unchanged. |
| SR-007 | Must | Production API documentation endpoints shall not be exposed when production mode is enabled. | `/docs`, `/redoc`, and `/openapi.json` are unavailable in production configuration. |
| SR-008 | Should | Database outages shall produce an explicit retryable response rather than a success-shaped response. | Operational database/interface errors produce HTTP 503 and `Retry-After: 5`. |
| SR-009 | Must | Timestamps written by the API shall be UTC-aware and date filtering shall use a consistent start-inclusive/end-exclusive interval. | Boundary fixtures at midnight and the next midnight are classified into exactly one day. |
| SR-010 | Must | Offline local storage shall protect operational records and credentials on a shared mobile device. | Local data is encrypted or protected by the platform-approved mechanism, is isolated by authenticated user/session, and is cleared or revoked on logout/device decommissioning. |
| SR-011 | Must | Synchronization shall preserve record integrity and prevent replay, duplication, or unauthorized alteration of queued records. | Tampered, duplicated, or replayed queue entries are rejected or deduplicated and recorded for investigation. |
| SR-012 | Must | The system shall enforce least privilege for operator, instructor, examiner, and administrator roles. | A role/resource/action authorization matrix is implemented and tested for both positive and negative cases. |
| SR-013 | Must | Operational and security audit records shall be retained, protected from ordinary user alteration, and searchable by authorized personnel. Offline records shall be retained until successfully uploaded or formally resolved. | Retention, access, export, tamper-resistance, upload-confirmation, and formal-resolution tests pass under the approved UK GDPR and MOD JSP policy baseline. |
| SR-014 | Must | The system shall protect personal, operational, and defence-sensitive information in transit, at rest, in logs, exports, backups, and error messages in accordance with UK GDPR and applicable MOD JSP controls. | Security and privacy review finds approved encryption/configuration, access controls, retention/deletion handling, and no secret, token, or unnecessary sensitive-data disclosure. |
| SR-015 | Must | The system shall fail safely when connectivity, identity, storage, or synchronization dependencies are unavailable. | The user sees an explicit state, no false success is shown, unsynchronized records remain recoverable, and the escalation rules in FR-063–FR-064 are triggered. |
| SR-016 | Must | After the database becomes reachable again following an outage, the API shall serve requests successfully within 30 seconds without restarting the service (Q-022). | In a fault-injection test that makes the database unavailable and then restores it, requests during the outage receive the SR-008 response, and the first successful request after restoration occurs within 30 seconds with no service restart. |

## 3. Measurable quality requirements

These targets are proposed test or evaluation criteria for the coursework. They
are deliberately measurable; where current evidence does not meet a target,
the gap belongs in the limitations section rather than being hidden.

| ID | Priority | Quality attribute and target | Measurement |
|---|---|---|---|
| QR-001 | Must | Functional correctness: all Must functional and safety requirements shall have at least one passing automated test and one negative/edge test where applicable. | Requirements-to-test traceability review and test report. |
| QR-002 | Must | Regression coverage: the backend and frontend test suites shall each pass with at least 80% line coverage, measured separately (Q-009). | Backend: `cd backend && coverage run -m pytest && coverage report -m --fail-under=80`. Frontend: `npx vitest run --coverage` with an 80% line-coverage threshold. |
| QR-003 | Must | Frontend regression: type checking, linting, and all frontend tests shall pass. | `npx tsc -b`, `npx oxlint -c .oxlintrc.json`, and `npx vitest run --coverage`. |
| QR-004 | — | Retired 2026-11-30: superseded by QR-016 (decision Q-021). The ID is kept so it is not reused. | — |
| QR-005 | Should | Export responsiveness: a normal one-day export of up to 35 launches shall complete within 5 seconds at the 95th percentile. | Timed browser/integration export test. |
| QR-006 | Must | Data integrity: no test run shall leave duplicate launch numbers for a winch/drum or records outside the requested squadron. | Database invariant queries after unit, integration, and concurrency tests. |
| QR-007 | Must | Security isolation: 100% of cross-squadron authorization probes shall be rejected. | Parameterized authorization test matrix. |
| QR-008 | Should | Availability/error handling: simulated database and identity-provider failures shall produce explicit, documented errors in 100% of tested cases. | Fault-injection tests and UI error assertions. |
| QR-009 | Should | Usability: each core workflow can be completed with touch-accessible controls and visible validation/error feedback. Keyboard support is not required (Q-019, C-001). | Accessibility/manual review checklist plus component tests for disabled/invalid states. |
| QR-010 | Should | Portability: the client shall build and its automated tests shall run on the CI Node version; the backend shall run on the CI Python version. | Reproduction of both CI jobs from clean dependency installation. |
| QR-011 | Should | Maintainability: domain rules shall remain in backend domain modules/repositories and feature rules in frontend feature modules. | Review checklist and import/layering checks. |
| QR-012 | Could | Observability: failed API actions shall be diagnosable from structured server logs and client error messages without exposing tokens or sensitive claims. | Log inspection under representative failures and secret-redaction review. |
| QR-013 | Must | Offline synchronization reliability: at least 99.9% of valid queued records shall be synchronized without loss or duplication in a representative fault-injection test. | Run a documented queue/reconnect test with known record count and compare local/server/audit totals. |
| QR-014 | Must | Mobile usability: the core workflow shall be usable on supported mobile browsers on iPhones and Android phones in portrait orientation without horizontal scrolling or inaccessible touch controls. Keyboard support is not a release requirement. | Browser/device matrix and representative workflow execution using touch interaction. |
| QR-015 | Must | Production change control: every pull request targeting the production branch shall have approval from at least one human reviewer before merge. | Repository branch-protection configuration and merge-history inspection. |
| QR-016 | Should | Responsiveness: local interactions should complete within 0.1 seconds where technically possible; normal online user actions should complete within 1 second at p95, user actions that call the external STARS API within 2 seconds at p95 (Q-021), with no operation blocking the user for more than 10 seconds without visible progress. | Record p50/p95 timings for launch, day-log, sync, and export on representative mobile devices and network conditions. The thresholds use Nielsen Norman Group response-time guidance: [0.1 seconds feels instantaneous, 1 second preserves flow, and 10 seconds is the upper attention limit](https://www.nngroup.com/articles/response-times-3-important-limits/). |
| QR-017 | Should | Architecture documentation shall describe the current backend domains, frontend feature boundaries, state flow, transaction ownership, and key architectural decisions. | README, diagrams, ADRs, and boundary documentation exist, are linked, and match the implementation. |
| QR-018 | Should | Repository onboarding documentation shall enable a new contributor to locate backend domains, frontend features, tests, and local boundary checks without reading source code first. | A documented onboarding walkthrough is independently followed and reviewed. |
| QR-019 | Should | Architecture and module-boundary rules shall be enforced by automated or repeatable checks. | Import-linter/frontend boundary checks run successfully in CI or the documented local workflow. |

## 4. Constraints and external interfaces

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| CR-001 | Must | The client shall use the repository's React, TypeScript, Vite, and MUI stack. | Production build completes without introducing a second UI/runtime framework. |
| CR-002 | Must | The backend shall expose the documented FastAPI REST interface and use asynchronous SQLAlchemy sessions. | API contract tests pass and repository operations do not require synchronous session access. |
| CR-003 | Must | MySQL shall be supported for deployed persistence and the test suite shall be runnable against the repository's in-memory SQLite test setup. | Migration/startup path works for MySQL and automated tests run without a live MySQL instance. |
| CR-004 | Must | The API shall support CORS only for configured origins and the methods/headers required by the client. | Allowed origins succeed; unconfigured origins are not granted credentials. |
| CR-005 | Should | The Excel export shall remain compatible with the supplied `winch_log.xltx` template structure. | Workbook generation preserves required sheet/cell layout and opens as a valid workbook. |
| CR-006 | Must | Environment-specific credentials and database settings shall be supplied through environment configuration, not committed source literals. | Clean configuration review finds no required secret embedded in application code. |
| CR-007 | Must | The deployment shall configure authentication only through Clerk (`CLERK_*` on the backend; the Clerk publishable key and `VITE_CLERK_JWT_TEMPLATE` on the frontend). Microsoft sign-in shall be enabled as a Clerk connection, not as a separate integration. | Production configuration contains no identity-provider settings other than Clerk's, and the Clerk dashboard shows the Microsoft connection enabled with restricted sign-up. |
| CR-008 | Must | The final deployment shall support the agreed mobile browser/device matrix and intermittent-connectivity operating model. | Clean-install/device tests pass for every approved matrix entry. |

## 5. Out of scope

The following are not currently requirements of this system under test:

- automated physical winch control or telemetry;
- replacement of the external identity providers;
- editing or deleting historical day logs other than the supported launch undo;
- administrative CRUD for squadron master records;
- native mobile applications, unless a later decision requires a packaged app
  rather than a mobile web deployment.