# Viking Winch requirements

This directory is the requirements baseline for the Viking Winch Log Keeper
final feature-complete deployment and for issue #124. It describes the target
product behaviour, including planned functionality that is not yet implemented,
then adds measurable quality targets suitable for selecting and evaluating
tests.

## Contents

- [system-requirements.md](system-requirements.md) — the requirement catalogue.
- [traceability.md](traceability.md) — requirement levels, implementation
  evidence, and suggested test approaches.
- [assumptions-and-open-questions.md](assumptions-and-open-questions.md) —
  settled product decisions and the remaining stakeholder questions.

The supplied coursework documents remain in this directory as source material:

- `coursework_1.pdf`
- `software-testing-grading-scheme_0.pdf`
- `software-testing-portfolio-template.pdf`
- `software-testing-tutorial-lo1_0.pdf`

## Scope and stakeholders

The system replaces paper winch log sheets for gliding operations. The
principal stakeholders are:

| Stakeholder | Need |
|---|---|
| Winch operator | Select a winch, complete checks, record launches, and close the day. |
| Trainee | Be recorded against a sign-on and, where applicable, operate a launch under supervision. |
| Supervisor/instructor | Record remarks and repairs with worker and supervisor identities. |
| Squadron administrator | Retrieve/export records and administer winches, operators, launches, and day logs within the squadron. |
| Instructor/examiner | Administer operational records and supervise/verify repairs and trainee activity. |
| System administrator | Administer users and operational data, but not squadron master records unless separately authorized. |
| Maintainer/developer | Preserve data integrity, security, testability, and deployability. |

## Requirement notation

- **FR** — functional requirement.
- **SR** — safety, security, or data-integrity requirement.
- **QR** — measurable quality requirement.
- **CR** — constraint or compatibility requirement.
- **OR** — operational/reporting requirement.

Each requirement has a priority:

- **Must** — required for the core workflow or safe data handling.
- **Should** — important supporting behaviour.
- **Could** — useful but not essential to the minimum workflow.

The catalogue distinguishes:

1. **Observed baseline** — directly supported by the current code and tests.
2. **Coursework target** — a measurable target to validate, improve, or
   explicitly discuss as a limitation. A target is not claimed to be met just
   because it is written here.

## System boundary

The system under test includes the React/Vite web client, FastAPI API,
SQLAlchemy persistence layer, authentication integration, spreadsheet export,
and the CI test automation in this repository. External identity providers,
the MySQL service, browsers, and the user's operating environment are
dependencies rather than components controlled by the application.

## Assumptions and decisions for this baseline

- A “day” is the calendar date used by the application for the selected
  winch; API day queries use an inclusive start and exclusive next-day bound.
- A launch number is per winch and drum. A burn is a recorded launch event
  without a new numbered launch.
- The current implementation allows repeated day-log entries at the API level;
  the UI guides the normal sequence. Tests should therefore cover both the
  intended UI sequence and direct API edge cases.
- MSAL is the sole production login method. Clerk remains a test/development
  integration only and must not be presented as a final-deployment login
  option. The authenticated principal must still be mapped to the relevant
  squadron/operator before data is accessed.
- The final deployment shall support offline-first operation on mobile devices:
  operators may use one shared device through the day, with local logs queued
  and synchronized when Wi-Fi becomes available.
- The final deployment shall provide administration for operators, instructors,
  examiners, and administrators to manage day logs, winches, launches, and
  operators. Squadron master-data administration remains out of scope.
- Quality targets in `system-requirements.md` are proposed coursework targets
  where the codebase does not already state a numeric service-level agreement.
- The repository is the implementation baseline, not proof that every
  requirement is currently satisfied. The traceability document identifies
  evidence gaps that must be addressed by the portfolio's test results.