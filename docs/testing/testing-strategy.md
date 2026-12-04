# Test strategy: scope, levels and approach


%%<One or two sentences: what this document is, and which full catalogue it
draws from. Link to ../requirements/system-requirements.md and the assumptions register.>

One or two sentences: how many requirements you chose and the principle you
used to choose them (e.g. implemented, and each a different kind).>
%%

## 1. Selected requirements by type

| Type | ID | Requirement (short form) | Level | Fit criterion (how you'd judge pass/fail) | What makes it distinct |
|---|---|---|---|---|---|
| Security | FR-024 | Launch actions must be authorised against the principal and winch | Integration | Pass: Unauthorised principal, repo never called. | Testing access control of users|
| Safety | FR-027 | Repair worker and supervisor must be authorised and distinct | Integration| Pass: Identical worker and supervisor -> repo never called. | Testing safety critical action can't happen|
| Correctness| FR-035 | Exported cable-check identity is operator with cable check log in db| Unit | Pass: cable_check log identity == output excel cable_check identity| Testing exact values match, including testing .xls cell values |
| Data integrity| SR-003| All day_log and launch records references must not be orphans | Integration | Pass: All references link to real records.| Testing database values|
| Liveness | SR-016 | After db back online, API responsive within 30 seconds without restarting | System | Pass: after crash, API health check success response <= 30 seconds after db with no manual intervention. | Testing recoverability of cloud service in measureable time |
| Timing| QR-016 | Local interactions should complete within 0.1 seconds, external actions should complete within 1 second at p95. | System | Pass: Timed local interactions taken <= 0.1 seconds, with actions calling the API taking < 1 second.  | Statistical testing on user interaction through complete stack|
| Usability| QR-014 | Core workflow shall be usable on mobile vertical portrait form factors. | User Acceptance | Pass: Real user able to sign winch daily checks and log 5 launches without asking for help. | Physical person testing the app and sharing thoughts|
| Maintainability | QR-017 | Architecture docs shall accurately describe current domains, feature boundaries, transactions, etc| Review | Pass: Current documentation matches current implementation exactly. | Needs person to judge and use reasoning to compare models |


## 2. Type × level matrix

<!--
Guidance (1.1 + 1.2):
- Rows = requirement types from section 1; columns = levels.
- Put each requirement ID in the cell for its PRIMARY level.
- An auditor should see the spread at a glance. Empty columns are a
  signal to fix or to explain.
-->

| Type | Unit | Integration | System | Review  | User Acceptance |
|---|---|---|---|---|---|
| Security | | FR-024| | | |
| Safety| | FR-027| | | |
| Correctness | FR-035 | | | | |
| Data integrity | | SR-003 | | | |
| Liveness | | | SR-016| | |
| Timing | | | QR-016| | |
| Usability | | | | | QR-014|
| Maintainability | | | | QR-017| |

## 3. Sub-systems and interfaces

<!--
Guidance (1.2):
- The tutorial sheet says: where a system has clear sub-systems, discuss
  requirements for those sub-systems and how they integrate.
- Briefly describe the layers or components a request passes through, using
  your real directory or module names. Point to existing architecture
  docs/diagrams rather than redrawing them.
- Then list the interfaces (seams) that integration tests would target.
  For each, note what could go wrong at that seam.
-->

<Short description of the main components, in the order a request flows through them.>

| Interface | Between | What could go wrong here |
|---|---|---|
| <I1> | <component A> and <component B> | <failure mode at this seam> |

## 4. Decomposition chains

<!--
Guidance (1.2, what lifts this from a 3 to a 4):
- Pick 2–3 SYSTEM-level requirements of different types.
- For each, show the integration-level requirement(s) and unit-level
  requirement(s) that together realise it (parent → child).
- Cite real files/functions (and line numbers if useful) so an auditor can
  check them in the repo.
- Where your own reading of the code or coverage shows something notable
  (e.g. a branch no test reaches), note it. That is your analysis, and it
  feeds later sections and LO3/LO4.
- Your LO1 study guide, section 5, has the decomposition rule and an example.
-->

### Chain A: 
%% <ID, <short name (<type) %%

| Level | Requirement (what must hold at this level) | Where in the code |
|---|---|---|
| System | <user-facing behaviour> | <file / component> |
| Integration | <behaviour across an interface from section 3> | <file:lines> |
| Unit | <behaviour of a single function/class> | <file::function> |

<Optional: one or two sentences on anything you noticed while tracing this chain.>

### Chain B:
%%<ID, <short name (<type)%%

| Level | Requirement | Where in the code |
|---|---|---|
| System | | |
| Integration | | |
| Unit | | |

### Chain C (optional): 
%%<ID, <short name (<type)%%

## 5. Test approach per requirement

| ID     | Technique(s)                                                        | Why this technique fits this requirement                                                                                                                                                                                                                                                                                       | Alternatives rejected (and why)                                                                                                                                                                                                 | Scaffolding & observability needed                                                                                                                                                                       |
| ------ | ------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| FR-024 | Decision table                                                      | Principals' parameters vary greatly; a decision table covers every relevant combination of principal configuration.                                                                                                                                                                                                            | Equivalence partitioning: There are several distinct ways to fail the authorisation check, so one representative for "failing auth" is not comprehensive enough.                                                                | Scaffolding: fake principals with varied attributes. Observability: mocked repository records call counts, to confirm nothing is written for rejected requests.                                          |
| FR-027 | Pairwise / combinatorial                                            | Six conditions, the full FR-027 text: the launch exists, the repair text is not empty, the worker and supervisor have distinct IDs, the worker is in the authorised squadron, the supervisor is in the authorised squadron, and the principal is authorised for the winch. Pairwise covers every pair of conditions in 8 tests (all valid, one per invalid condition, all invalid) instead of 64 full combinations, saving time and effort. | Decision table / full combinatorial: more test cases for little extra benefit compared with pairwise.                                                                                                                           | Scaffolding: fake principal authorisations; faked database results so the launch can be found.                                                                                                           |
| FR-035 | Equivalence partitioning                                            | Two partitions of input day logs: either the cable-check operator is the same as the exported .xls cable check operator, or not.                                                                                                                                                                                               | Boundary value analysis: there are no real boundaries in this requirement, so no boundaries to test.                                                                                                                            | Scaffolding: exportLog calls API functions to fetch winch data; these are stubbed so tests get controlled values that don't interfere. Observability: read the cell values of the generated spreadsheet. |
| SR-003 | Schema inspection                                                   | Every cross-table reference is a foreign key (models and Alembic migration), so the database itself rejects orphan records. Inspecting the schema proves the constraint exists for all references.                                                                                                                             | Query-based invariant checks: redundant where the database already enforces the constraint.                                                                                                                                     | Observability: the SQLAlchemy models, the Alembic migrations and the live MySQL schema.                                                                                                                  |
| SR-016 | Fault injection / recovery testing  + timing, repeated over 20 runs | Render the database unavailable on the test Railway test environment, then restore it. Start timing when the database comes back online; stop at the first successful health check, polling every 0.5 s. 20 runs (rule of three) gives 95% confidence of failure rate being below 15%.                                         | Chaos engineering: the requirement concerns a single controlled fault, not continuous, randomised failures. Restarting the API manually: wouldn't test the API's ability to reconnect to the database after a temporary outage. | Observability: a defined, timestamped "database online" event; timestamped health-check responses.                                                                                                       |
| QR-017 | Inspection / review against a checklist                             | A manual check that the docs and diagrams (transactions, architecture, flows, infrastructure) match the current implementation.]                                                                                                                                                                                               | Automated dependency analysis: only checks imports; it can't verify transaction behaviour, architecture, flows or infrastructure diagrams, which need a person to compare.                                                      | Observability: access to the code, docs and diagrams, plus a checklist and findings log to record mismatches.                                                                                            |
| QR-014 | Usability testing                                                   | Real user attempts the core workflow on Android only: 2 phone sizes × 2 browsers, in portrait.]                                                                                                                                                                                                                                | Heuristic evaluation: no usability expert is available on a solo project. Automated end-to-end tests: passing proves the buttons work, not that the UI is usable.                                                               | Scaffolding: a full-stack test environment reachable from multiple phones and browsers. Observability: a way to record task success and user comments.                                                   |
| QR-016 | Statistical testing + random testing                                | Actions are sampled at random, weighted by an operational profile estimated from two years' winch-driving experience (~90% launch actions, the rest mainly DI signing). Each is timed from the button click being registered to the visual response. Reported as p95 per action type (launch, DI sign), about 20 timings each. | Single timed test: one run can pass by luck; stable, predictable timings need repeated statistical measurement. Load/stress testing: expected concurrency is very low (about one request a minute, 9–5 at weekends).            | Observability: timestamps for each click and its visual response, which aren't captured today (→ LO2 instrumentation).                                                                                   |


### Techniques deliberately not used

| Technique                                            | Why not used for this system / scope                                                                                                                                                                                                                                                                                                 | Risk of not using it                                                                                                                                                                                              |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Category-partition / classification tree method      | The selected requirements turn on a few yes/no conditions (authorised, distinct, record exists), not on parameters with many values. The decision table (FR-024) and pairwise set (FR-027) already enumerate those conditions, so this testing technique adds effort without adding tests.                                           | There's no explicit record that every choice of every parameter is used. If there is a combination not in the decision table, a broken check could go unnoticed.                                                  |
| Catalogue-based testing                              | Most selected inputs are IDs, flags and small fixed payloads, with no lists or strings for a catalogue (empty, one, many, max) to act on.                                                                                                                                                                                            | Faults relating to export sheet overflows. `exportLog.ts` fills 15 rows on the first sheet and 20 on each overflow sheet, so 0, 15, 16, 35, etc launches are untested edge cases.                                 |
| Grammar / syntax-based testing                       | No input is a structured language or format that VikingWinch parses itself. Requests are JSON fields typed by Pydantic (e.g. `winch_id: int = Field(ge=1)`), so FastAPI and Pydantic do the parsing.                                                                                                                                 | Values that parse but are still incorrect, such as weird free text in remarks or repairs, or incorrect date strings in query parameters, could hit the db or export sheet.                                        |
| Branch (backend), condition, MC/DC and path coverage | Line coverage is the adequacy criterion for this scope: both CI jobs fail below 80% line coverage, and the `dev` ruleset blocks merging until they pass. Stronger structural criteria aren't pursued in this campaign, although the frontend gate also checks branch coverage because `vite.config.ts` sets an 80% threshold for it. | Line coverage counts a line as covered as soon as any test runs it. Compound if statements like in `auth.py:221` can be covered by one test, so broken or deleted sub-checks might not be tested.                 |
| Fault seeding                                        | Seeding needs known faults that mimic real ones. On a solo project, seeded faults are just my own guessed faults, which biases any estimate of remaining faults.                                                                                                                                                                     | I have no estimate on quantity of undiscovered faults. Also, nothing will measure the test-suite strength apart from line coverage.                                                                               |
| Cause-effect graphing                                | FR-024 has few, mostly independent causes, so the decision table can be written directly. A cause-effect graph is an intermediate step and would add effort without adding test cases.                                                                                                                                               | Constraints between causes aren't modelled explicitly.                                                                                                                                                            |
| Metamorphic testing                                  | Metamorphic testing is for when the correct output can't be known. Every selected requirement has a known expected output.                                                                                                                                                                                                           | Relations across operations aren't checked: adding a launch then undoing it should restore the same numbering, and changing the order of left and right launches shouldn't change either drum's numbers (FR-018). |
| SQL-injection testing                                | All queries go through SQLAlchemy's ORM with bound parameters. The only raw SQL is the health check, so there are no queries to attack.                                                                                                                                                                                              | A raw query added later (e.g. for reporting) would have no injection test guarding it.                                                                                                                            |

## 6. Appropriateness and limitations

<!--
Guidance (1.4, "assess the appropriateness"):
- The grading scheme: "you do not need to have a perfect choice of test type,
  understanding the limitations of your approach is as important as having a
  perfect match."
- For each approach in section 5, give a SPECIFIC limitation (not "tests can't
  prove correctness" on every row). Typical sources: wrong or missing partitions,
  weak oracle, test environment differs from production, no realistic data
  or workload, small samples, faults testing can't reveal (optimistic
  inaccuracy, from Y&P ch 2–3), manual/subjective judgement.
- Say what the CONSEQUENCE is (what could still be wrong if all tests pass)
  and a MITIGATION (a second technique, a review, a better environment,
  or "accepted risk" with reason).
- Your assumptions register's "If false" column is a good source here.
-->

| ID     | Limitation of the chosen approach                                                                                                                                                                                                                                           | Consequence (what could still be wrong if tests pass)                                                                                                         |
| ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| FR-024 | The principal is injected through a FastAPI dependency override, so the decision table does not test how a principal is built from a real token. Leaving a conditions out of the table, such as the individual-operator check at `auth.py:236`, drops every dependant rule. | A token that maps to the wrong squadron or operator could still be authorised, and any rule built on a missing condition is never tested.                     |
| FR-027 | Pairwise only guarantees that every pair of the six conditions appears together. It doesn't cover three-way or higher combinations, and in the all-invalid test the first failing check hides the others.                                                                  | A fault only appearing when three conditions hold at once could be missed by a passing pairwise set.                                                          |
| FR-035 | The two partitions are not defined by the real input day logs. Inputs such as no cable-check record, or more than one in a day, are not partitions.                                                                                                                         | An export could show a blank cable-check name, or incorrect name entirely on a day if multiple cable checks are logged, but both partitions would still pass. |
| SR-003 | Inspecting the models and migrations does not say anything about the live MySQL schema. And the test suite runs on SQLite, which doesn't enforce foreign key.                                                                                                               | Cross-squadron records can exist if a live database that has drifted from the Alembic head, or a test that inserts an orphan, would go unnoticed.             |
| SR-016 | 20 runs with no failures only shows that recovery fails less than 15% of the time (at 95% confidence).                                                                                                                                                                      | If recovery failed 1 outage in 30, a 20-run test would still pass roughly half the time.                                                                      |
| QR-017 | I am reviewing, but I also wrote the code. The docs could be correct when you review it but get outdated the next day. Some docs describe and ideal or target architecture that doesn't match the real code, so the checklist will have to account for this.                | There could be mismatches I don't notice notice, or ones I introduce after the review. and target designs could be mistaken for current behaviour.            |
| QR-014 | QR-014 names iPhones and Android phones, but the plan tests Android only, and every iOS browser uses Safari, which lays pages out differently. The test user's task covers only part of the nine step path in `traceability.md`.                                            | iOS-only layout faults including inaccessible buttons due to impossible scrolling or sizing issues.                                                           |
| QR-016 | QR-016's fit criterion includes representative mobile devices and network conditions, but timings measure off-airfield (e.g. on home Wi-Fi) against an ideal test environment will be faster than real use.                                                                 | Launch and DI timings could pass at home but still be outside required limits on a weaker mobile connection at the airfield.                                  |
### Overall assessment

<!--
Guidance (1.4): a short paragraph, in your own words:
- How well does the SET of approaches cover the selected requirements?
- Where is confidence weakest, and why?
- Which requirement types are well served by testing, and which rely on
  review, inspection or judgement instead?
-->

%%<Your assessment paragraph.%%

## 7. Deliberately excluded

<!--
Guidance:
- List what you are NOT testing in this campaign, and why (e.g. specified but
  not implemented, no environment available, out of the system boundary).
- Also name any requirement TYPE you have not covered and why.
- Recording exclusions with reasons shows judgement; it is not a weakness.
-->

- <requirement(s) or area>: <reason>%%
%
<!--
FINAL CHECK before committing (grading scheme LO1 + auditor guidance):
1.1 [ ] Several clearly different requirement types, each with a measurable fit criterion
1.2 [ ] Unit, integration AND system levels all appear; at least two chains with real file references
1.3 [ ] Every selected requirement has a precisely named technique with a requirement-based reason
    [ ] A range of techniques (not one technique everywhere), incl. at least one non-test method
    [ ] At least one alternative rejected per row; excluded techniques listed
1.4 [ ] A specific limitation, consequence and mitigation for every row
    [ ] Overall assessment paragraph written
All [ ] Exclusions recorded with reasons
    [ ] Everything in your own words, and you could defend every row out loud in the 1-to-1
    [ ] All placeholders, comment blocks and LO/course wording deleted
-->