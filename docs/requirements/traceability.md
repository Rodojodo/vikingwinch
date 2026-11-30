# Requirements traceability and test basis

This document turns the catalogue into a practical Software Testing
coursework test basis. It records the requirement level, implementation
evidence, and a suitable testing approach. The links point to the current
repository rather than claiming that every requirement is already fully
tested.

## Requirement levels

| Level | Requirement IDs | Main implementation evidence | Primary test level |
|---|---|---|---|
| System | FR-001–FR-006, FR-007, FR-013, FR-017, FR-020–FR-062, SR-001–SR-016, QR-005–QR-019 | `vikingwinch-frontend/src/pages/App.tsx`, `WinchOpsPage.tsx`, `WinchTab.tsx`; API routers under `backend/domain/`; `backend/main.py`; planned STARS, offline, admin, toolkit, repair, and trainee modules | End-to-end and system integration |
| Integration | FR-008–FR-012, FR-018–FR-024, FR-027, FR-030–FR-035, FR-037–FR-062, SR-002–SR-016 | `backend/domain/*/router.py`, `repository.py`, `schema.py`; frontend API clients/providers; planned local queue/sync/admin/STARS services; `backend/conftest.py` | API/component integration |
| Unit | FR-009, FR-018, FR-027, FR-029, FR-039–FR-040, FR-043–FR-044, FR-048–FR-053, FR-058–FR-065, SR-001, SR-004, SR-010–SR-012, QR-011–QR-014 | Pydantic validators, repositories, reducers/providers, mappers, qualification/permission helpers, offline queue/conflict/escalation helpers, aircraft-log estimate helpers, export helpers | Unit/property tests |
| Operational/CI | QR-002, QR-003, QR-010, QR-015, QR-017–QR-019, CR-001–CR-008 | `.github/workflows/backend-ci.yml`, `.github/workflows/frontend-ci.yml`, branch protection, `backend/pyproject.toml`, frontend `package.json` | Pipeline/review/build checks |

## Functional test basis

| Area | Representative test conditions | Techniques |
|---|---|---|
| Authentication | no token; wrong scheme; expired token; unknown issuer; wrong audience; missing squadron/operator mapping; valid Clerk/MSAL token | Equivalence partitioning, negative testing, decision table |
| Authorization | same squadron; different squadron; unknown winch; operator from another squadron; individual MSAL operator versus squadron-wide operation | Decision table, boundary/error guessing |
| Winch selection/status | empty squadron; one/multiple winches; duplicate tab attempt; default, DI complete, in-use, and finished statuses | State transition testing, equivalence classes |
| DI | missing values; zero; decimal drum values; negative values; malformed hours; cloud values missing; changed one drum; changed both drums | Boundary value analysis, input partitioning, state testing |
| Sign-on | no trainee; valid trainee; current operator as trainee; reload existing log; cross-squadron operator | Decision table, data-flow testing |
| Cable check/launch gate | launch before cable check; after cable check; after finish; left/right drum; first and subsequent numbered launch; burn; undo | State transition, concurrency, pairwise drum/burn combinations |
| Corrections | no drum; left only; right only; both; negative; maximum integer; no DI; after finish | Boundary value analysis, transaction/atomicity testing |
| Remarks/repairs | no previous launch; empty text; normal remark; repair text in remarks panel; worker equals supervisor; valid worker/supervisor; repeated append | Equivalence classes, decision table |
| Finish day | no DI hours; equal stop/DI hours; lower stop hours; decimal stop hours; valid stop; launch after finish | Boundary values, state transition |
| Retrieval/export | day boundary timestamps; no records; multiple sign-ons; different cable-check/finish operators; burns; remarks and repairs; more than 15 launches | Boundary/date testing, data mapping, oracle comparison |
| Offline/synchronization | initial cache; offline launch/day log; shared-device operator switch; reconnect; duplicate upload; partial failure; server-wins conflict; end-of-day notification; one-month admin escalation; logout/device loss; aircraft-log estimate | State transition, fault injection, property-based/idempotency testing, notification/oracle testing |
| Administration | role/resource/action matrix; valid CRUD; invalid role; audit fields; historical record correction; concurrent admin/operator changes | Decision table, authorization testing, audit/oracle comparison |
| STARS qualification | green/amber/blue/red/nil states; qualification refresh; solo DI; trainee sign-on; launch; stale/cache/API failure | State transition, decision table, fault injection, authorization |
| Toolkit checks | after sign-on; after repair; duplicate sign-off; pending check; export; offline queue | State transition, idempotency, integration/export oracle |
| Repair authorization | pending task; authorized approval/rejection; unauthorized API; multiple supervisors; unresolved approval at finish | Role decision table, negative authorization, audit verification |
| Trainee privacy/progression | anonymous create; multiple entries; named identity absent; role access; update audit | Equivalence partitioning, privacy/security review, authorization |
| Role-restricted sign-on | operator, instructor, examiner, trainee, mixed-role principals; UI and direct API paths | Decision table, negative testing, pairwise role combinations |
| Hours model | hours on DI/finish; hours on sign-on/cable-check/launch; historical migration; export/reporting | Domain invariant, schema validation, migration and oracle testing |

## Quality test basis

### Performance

Create a representative seeded squadron containing multiple winches/operators
and at least 35 launches. Measure authenticated read, write, and export
latencies separately. Report environment, sample count, median, p95, and
failure count against QR-005 and QR-016. Do not infer production performance
from unit-test runtime.

### Reliability and fault handling

Inject database connection failures into `/health` and representative read/write
routes, and make the identity-provider key/configuration lookup fail. Verify
the documented HTTP status, retry header, UI error, and absence of a
success-shaped state update.

### Security and privacy

Use test identities and synthetic service numbers only. Verify token
validation, squadron isolation, resource-level authorization, production
MSAL-only configuration, documentation exposure, CORS behaviour, offline
storage/synchronization protection, role-based administration, audit
integrity, and that logs/errors do not contain bearer tokens or complete
claims. The product baseline is UK GDPR and applicable MOD JSP controls.

### Usability and accessibility

Review the core path:

1. authenticate;
2. select a winch;
3. complete DI;
4. sign on;
5. sign cable check;
6. record left/right launch;
7. add a remark or repair;
8. finish the day;
9. export the log.

For each step, check touch-target size and reachability in portrait
orientation, visible labels, disabled states, validation feedback, error
recovery, and responsive layout. Component tests should cover the highest-risk state changes; manual evidence can cover
visual and assistive-technology observations.

## Existing evidence and remaining gaps

The repository already contains backend route/repository tests, frontend
component/hook tests, and CI jobs for backend coverage/linting and frontend
typecheck/lint/test coverage. The following are important evidence gaps to
address or discuss in the portfolio:

- no single requirements-to-test matrix was previously committed;
- performance targets and representative load measurements are not stated in
  the application;
- concurrency and launch-number uniqueness need explicit stress coverage;
- complete cross-squadron negative coverage should include every resource route;
- export cell-level tests, especially cable-check versus finish-day identity,
  need explicit fixtures;
- end-to-end browser and accessibility evidence is not equivalent to unit
  coverage;
- the frontend CI workflow runs on pull requests, so a coursework report
  should show a successful run rather than only citing the YAML definition.
- offline-first storage, synchronization, conflict recovery, shared-device
  isolation, and administrative role workflows are target features not yet
  evidenced by the current implementation;
- the exact applicable MOD JSP documents and compliance ownership still need
  to be named by the responsible defence authority;
- aircraft-log estimation needs its source interface, matching rules, and
  confidence calculation to be specified;
- notification channels and retry/escalation delivery guarantees need to be
  implemented and tested.

## Traceability rule

When adding a test, reference at least one requirement ID in the test name,
test description, or adjacent test documentation. When changing behaviour,
update the requirement acceptance condition and this matrix in the same
change. A requirement is not considered covered merely because code exists:
there must be an executable check, an inspected artefact, or an explicitly
recorded limitation.