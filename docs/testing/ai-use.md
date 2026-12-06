# Use of AI in this coursework

The course allows AI-generated tests as long as the choice is explained and the use is acknowledged. This file does that: it says why I used AI, what it did, and what I did.

## Why I used it

I wanted to test VikingWinch with a wider range of techniques than unit and integration tests alone: fault-injection recovery testing (SR-016), statistical timing with an operational profile (QR-016) and a usability session (QR-014). Each of these needed substantial tooling, such as a driver that stops MySQL through Railway's API and a Playwright timer injected into the page. I couldn't have built that tooling by myself in the time available. So I used AI (Claude, by Anthropic) to write the code and the documents. That let me put my effort into deciding what to test, how, and what the results mean.

I know this goes further than the course's expectation that students write their own tests, and I've chosen to say so plainly rather than understate it.

## The decisions were mine

Every testing decision in this campaign was made by me. Claude did not choose for me. When it set out options, I picked between them, changed them or rejected them. When I didn't know a technique, I asked for a list of the options and their trade-offs, and then chose. My decisions include:

- **Scope.** Which 8 requirements to test, and the types and levels they cover.
- **Requirement answers.** The answers to the open questions that set the targets, for example a 30 s recovery limit for SR-016 and keeping QR-016's 1 s limit over QR-004.
- **Techniques.** I chose a decision table for FR-024 and rejected equivalence partitioning: there are several different ways to fail the authorisation check, so one representative of "failing auth" isn't enough. I chose pairwise for FR-027. I chose equivalence partitioning for FR-035 and rejected BVA, because the requirement has no real boundaries. I chose schema inspection for SR-003, because the database should not allow orphans by design. I chose to make QR-017 a manual check that the docs and diagrams match the code, not a random check of feature boundaries.
- **Operational profile.** QR-016's profile (about 90% launches, the rest mainly DI signing) is my estimate from two years as a winch driver.
- **Pass criteria and verdicts.** For example, on 5 Dec I decided that SR-016 accepts a late 503 as long as it carries `Retry-After`, and that a worker uvicorn replaces by itself doesn't count as a restart.
- **Findings.** How to treat each one (fix, accept or leave open), and the order of the remaining work.

## Where AI was used

- **Test code.** It wrote most of the new tests, for example `test_authz_fr024.py`, `test_repair_fr027.py`, `test_integrity_sr003.py`, `test_recovery_sr016.py`, the FR-035 partitions in `exportLog.test.ts`, and the `as_principal` fixture and foreign-key pragma in `conftest.py`.
- **Instrumentation and drivers.** It wrote `sr003_fk_report.py`, `sr016_recovery.py`, `qr016.spec.ts` with its timer, and `prod-xfail-gate.yml`.
- **Documents.** It drafted the LO2–LO5 evidence documents in this folder from my decisions: the plan, the report, the evaluation, the review and CI document, the test log and the results READMEs. It also did language editing of the portfolio.
- **Application code.** VikingWinch itself was also developed with AI help. The course allows this for the software under test.

## What I ran myself

I ran the live SR-003 schema query, the trial outages and the 20 SR-016 runs, both QR-016 runs, and the usability session with a real driver. I also reviewed the tests and results.

## Evidence

The chats in my Claude project record each decision as I made it. I'm happy to share them, and to walk through any part of the work in the 1-1.
