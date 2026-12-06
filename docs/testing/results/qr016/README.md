# QR-016 results

QR-016 fit criterion (test-plan §1): p95 ≤ 0.1 s for local actions and < 1 s for actions that call the API.

## Release of 2026-12-04

- **Site:** https://vikingwinch-benchmarking.up.railway.app, app bundle `/assets/index-CWjOx2E7.js`.
- **Driver:** [`backend/perf/qr016.spec.ts`](../../../../backend/perf/qr016.spec.ts), run from `backend/`. Chrome 158 with Pixel 7 emulation (412×839, touch), off-airfield.
- **Normal run:** [2026-12-04T204242-normal/](2026-12-04T204242-normal/summary.md). No throttling; 775 timings, 20:42–20:55 UTC; seed 1120632586.
- **Throttled run:** [2026-12-04T210850-lighthouse-mobile/](2026-12-04T210850-lighthouse-mobile/summary.md). +150 ms on every API and Clerk request, 1.6 Mbps down, 750 kbps up, CPU 4× slower; 677 timings, 21:09–21:25 UTC; seed 1122200963.

Both runs completed and every action got a response; none timed out.

All figures are in ms. "Bound" is the 95% upper confidence bound on the true p95, explained in each summary.md: at n = 59 it is the max, and for the launches it is the 521st (normal) or 427th (throttled) fastest timing.

| Action | Class | Limit | Normal: n | Normal: p95 | Normal: bound | Throttled: n | Throttled: p95 | Throttled: bound |
|---|---|---|---|---|---|---|---|---|
| Launch (Left / Right Drum) | api | < 1000 | 539 | 449 | 465 | 441 | 805 | 916 |
| Sign DI | api | < 1000 | 59 | 448 | 699 | 59 | 840 | 993 |
| Sign on to winch | api | < 1000 | 59 | 542 | 882 | 59 | 985 | **1064** |
| Sign Cable Check | api | < 1000 | 59 | 388 | 932 | 59 | 679 | 866 |
| Retrieve data from cloud | local | ≤ 100 | 59 | 16 | 16 | 59 | 31 | 57 |

Every p95 is within its limit in both runs. Every bound is within its limit except one: Sign on to winch in the throttled run. That is not one of the three actions the runs were sized for (launch, Sign DI and retrieve), and its p95 of 985 ms passes.

### Where the time goes

Every API action makes exactly one `/api/` request, and that request is most of the time. The rest, from the response arriving to the frame showing it, is the browser's share:

| Action | Browser share, normal (median) | Browser share, throttled (median) |
|---|---|---|
| Launch | 14 | 55 |
| Sign DI | 16 | 60 |
| Sign on to winch | 27 | 112 |
| Sign Cable Check | 17 | 78 |

Sign on to winch has the largest browser share because it renders a new screen. With the CPU 4× slower, that share is about 110 ms, which is why it alone misses the bound.

Timings of 1 s or more:

- **Normal:** 1 of 539 launches (1053 ms, of which 1040 ms was the API request).
- **Throttled:** 7 of 441 launches and 2 of 59 sign-ons. The API request took 930–1150 ms in each. Six of the seven launches fell between 21:15 and 21:17 UTC, so a slow patch on the server or network is the likely cause, not the app.

Launches were spread evenly across the drums: 273 left and 266 right in the normal run, 221 and 220 in the throttled one.

### Limitations

- **Emulation:** this is Pixel 7 emulation in desktop Chrome, not a real phone. The CPU slowdown is relative to this machine.
- **Throttled profile:** the 150 ms is added on top of this machine's own network, so the profile is slightly pessimistic (F-13).
- **End point:** the timer stops at the frame in which the response is in the DOM, so the paint itself isn't counted (about one frame, ≈ 16 ms).
- **Location:** off-airfield timings are optimistic. One session at the airfield with a real phone is still to do (test-plan §4).
- **Sample size:** launch, Sign DI and retrieve were run until each had 59 timings. Sign on and Sign Cable Check come once per new day, so they also have exactly 59.

### Statistics correction (F-14)

The summaries were rebuilt on 2026-12-05 from the unchanged `timings.csv` files. The first version judged each action by its max, which is the right 95% bound only at n = 59. For the launches it gave "no", because of one 1053 ms launch out of 539, although the correct bound is 465 ms.

[`perf/qr016-report.ts`](../../../../backend/perf/qr016-report.ts) now takes the binomial order statistic (`p95BoundRank`), and `npm run perf:check` tests it against ranks computed in Python.
