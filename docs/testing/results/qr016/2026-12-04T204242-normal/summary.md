# QR-016 timing run 2026-12-04T204242-normal

| Setting | Value |
|---|---|
| Date | 2026-12-04T20:55:02.452Z |
| Site | https://vikingwinch-benchmarking.up.railway.app (app bundle `/assets/index-CWjOx2E7.js`) |
| Browser | Chrome 158.0.8127.107, Pixel 7 emulation, 412×839, touch |
| Profile | `normal`: No throttling: this machine's network and CPU |
| Operational profile | 90% launch; otherwise a new day (reset, retrieve, sign DI, sign on, sign cable check) |
| Seed | 1120632586 (rerun with `QR016_SEED=1120632586`) |
| Target | at least 59 timings each for launch, di_sign, retrieve |
| Run | completed |

| Action | Class | Limit (p95) | n | No response | Median (ms) | p95 (ms) | 95% bound on p95 (ms) | Max (ms) | Median API (ms) | p95 within limit | Bound within limit |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Left Drum / Right Drum | api | < 1000 ms | 539 | 0 | 350 | 449 | 465 | 1053 | 337 | yes | yes |
| Sign DI | api | < 1000 ms | 59 | 0 | 348 | 448 | 699 | 699 | 330 | yes | yes |
| Sign on to winch | api | < 1000 ms | 59 | 0 | 339 | 542 | 882 | 882 | 311 | yes | yes |
| Sign Cable Check | api | < 1000 ms | 59 | 0 | 323 | 388 | 932 | 932 | 307 | yes | yes |
| Retrieve data from cloud | local | ≤ 100 ms | 59 | 0 | 15 | 16 | 16 | 16 | – | yes | yes |

Each timing runs from the click event's timestamp to the first animation frame in which the
expected response is in the DOM, both on the page's clock (`perf/timing.ts`). The paint after
that frame is not included. "Median API" is the time spent in `/api/` requests during the action.
p95 is nearest-rank. "95% bound on p95" is the timing that lies at or above the true p95 with
95% confidence (a binomial order statistic, with no assumption about the distribution). It needs
n ≥ 59: at 59 it is the max (test-plan §6), and with more timings it sits below the max. So
"Bound within limit" is the stronger result. Raw timings: `timings.csv`.
