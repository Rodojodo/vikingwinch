# QR-016 driver trial runs, 2026-12-04

Short runs (QR016_SAMPLES=1 or 2) to check the driver and its timer against
https://vikingwinch-benchmarking.up.railway.app before the full runs. They are not
QR-016 results: n is far too small.

## Normal profile, seed 8

[2026-12-04T203855-normal/](2026-12-04T203855-normal/summary.md). 18 timings, all ok. Ten launches in a row, so the
drum alternation was exercised: a drum is disabled while it is ahead, and both
pause briefly once level. Every API action takes slightly longer than its own
`/api/` request (e.g. launch 321 ms against 309 ms), so the end point comes after
the response arrives. The local action ("Retrieve data from cloud") takes about
15 ms, about one frame.

## Throttled profile: finding F-13

The first throttled trial used Chrome's network latency setting (150 ms). The API
times did not move (launch 326 ms, API 267 ms; normal 284–304 ms, API 272–291 ms),
although the CPU slowdown did show (retrieve 15 → 34 ms). A check outside the
driver showed why: Chrome treats latency as a minimum per request, not an addition.

    no throttling:                       fetch 33, 29, 29 ms
    latency 1000 (emulateNetworkConditions):        1002, 1002, 1002 ms   (not 1029)
    latency 1000 (emulateNetworkConditionsByRule):  1001, 1002, 1002 ms

The app's API calls already take about 290 ms, so a 150 ms minimum never applied.
The driver now holds each API and Clerk request for 150 ms before sending it
(DevTools protocol `Fetch.requestPaused`), which adds the latency:

    /api/ request, no delay:   43, 33, 37 ms
    /api/ request, +150 ms:   184, 184, 184 ms   (other requests unchanged: 29, 29, 27 ms)
    after a reload:           189, 183, 189 ms

Rerun with seed 7, 2 timings per action, throttled:

| Action | Duration (ms) | API (ms) |
|---|---|---|
| Retrieve data from cloud (local) | 31, 43 | – |
| Sign DI | 581, 569 | 498, 509 |
| Sign on to winch | 605, 559 | 465, 444 |
| Sign Cable Check | 546, 503 | 457, 428 |
| Launch | 608, 579 | 545, 516 |

API times now rise by about the 150 ms added, plus the CPU slowdown.
