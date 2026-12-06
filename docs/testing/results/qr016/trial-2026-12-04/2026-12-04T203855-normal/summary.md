# QR-016 timing run 2026-12-04T203855-normal

| Setting | Value |
|---|---|
| Date | 2026-12-04T20:39:13.660Z |
| Site | https://vikingwinch-benchmarking.up.railway.app (app bundle `/assets/index-CWjOx2E7.js`) |
| Browser | Chrome 158.0.8127.107, Pixel 7 emulation, 412×839, touch |
| Profile | `normal`: No throttling: this machine's network and CPU |
| Operational profile | 90% launch; otherwise a new day (reset, retrieve, sign DI, sign on, sign cable check) |
| Seed | 8 (rerun with `QR016_SEED=8`) |
| Target | at least 2 timings each for launch, di_sign, retrieve |
| Run | completed |

| Action | Class | Limit (p95) | n | No response | Median (ms) | p95 (ms) | Max (ms) | Median API (ms) | p95 within limit | Max within limit |
|---|---|---|---|---|---|---|---|---|---|---|
| Left Drum / Right Drum | api | < 1000 ms | 10 | 0 | 317 | 432 | 432 | 307 | yes | yes |
| Sign DI | api | < 1000 ms | 2 | 0 | 298 | 309 | 309 | 278 | yes | yes |
| Sign on to winch | api | < 1000 ms | 2 | 0 | 343 | 357 | 357 | 308 | yes | yes |
| Sign Cable Check | api | < 1000 ms | 2 | 0 | 272 | 355 | 355 | 254 | yes | yes |
| Retrieve data from cloud | local | ≤ 100 ms | 2 | 0 | 15 | 15 | 15 | – | yes | yes |

Each timing runs from the click event's timestamp to the first animation frame in which the
expected response is in the DOM, both on the page's clock (`perf/timing.ts`). The paint after
that frame is not included. "Median API" is the time spent in `/api/` requests during the action.
p95 is nearest-rank. With n ≥ 59, the max is a 95% upper confidence bound on the true p95
(test-plan §6), so "Max within limit" is the stronger result. Raw timings: `timings.csv`.
