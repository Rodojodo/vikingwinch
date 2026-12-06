# SR-016 results

SR-016 fit criterion (system requirements): in a fault-injection test that makes the database unavailable and then restores it, requests during the outage get the SR-008 response (503 with `Retry-After: 5`), and the first successful request after restoration comes within 30 s, with no service restart. Test plan: 20 of 20 runs.

## Release of 2026-12-05: pass, 20 of 20

- **Run:** [2026-12-05T185843/](2026-12-05T185843/summary.md), 18:58–19:27 UTC, against Railway `benchmarking`. Driver: [`backend/scripts/sr016_recovery.py`](../../../../backend/scripts/sr016_recovery.py).
- **Fault:** MySQL stopped through Railway's API (`deploymentStop`) and restarted 30 s later (`deploymentRestart`).
- **Polling:** `/health` every 0.5 s from this machine, through the frontend's `/api` proxy, each request allowed up to 30 s. A probe inside the API container tried `SELECT 1` every 0.5 s.

| | Result |
|---|---|
| Runs passed | 20 of 20 |
| Database down (probe) | 32.5–33.1 s per run: 0.5 s after the stop was sent, until about 3.5 s after the restart was sent |
| Recovery: first 200 after the database was back | 0.04–0.06 s in every run (limit 30 s) |
| Outage requests with a 503 and `Retry-After: 5` | 1298 of 1298. None unanswered, none with another status |
| Time to that 503 | median about 10.1 s, slowest 18.6 s (F-15) |
| API main process (PID 1) and deployment | unchanged in every run |
| Workers replaced by uvicorn | 0 |

**Recovery is immediate.** The probe and the health checks ran in step, 0.5 s apart. In every run, the health request sent at the same moment as the probe's first successful attempt got a 200, about 40 ms later. So the first request after the database returned succeeded: the connection pool (`pool_pre_ping`) drops the dead connections and opens new ones by itself. In 2 runs, a request sent 0.5 s earlier also got a 200 while the probe still failed, which shows the database came back between two probes. The recovery figure is therefore accurate to the probe's 0.5 s spacing, which is far below the 30 s limit.

**Outage responses are slow (F-15, confirmed).** While MySQL is fully gone, each connection attempt waits for `asyncmy`'s default 10 s connect timeout, so most outage requests got their 503 after about 10 s. A few took longer, up to 18.6 s. Requests at the start of the stop, and while MySQL was starting, were refused at once and got a fast 503. Every request got the SR-008 response, which meets SR-008 (decision 2026-12-05: a late 503 counts). Clients still wait about 10 s for "retry shortly", and a short `connect_timeout` in `database/session.py` would fix that.

## Limitations

- **Leftover probes (F-16):** in this run, stopping a probe didn't end it in the container. Each one kept trying `SELECT 1` every 0.5 s until its own limit of about 6 minutes, so runs 2–20 started with 1–4 earlier probes still running.
  - They are separate processes from the API, sharing none of its connections, so they can't have changed the API's 503s or its recovery.
  - They did add up to 8 connection attempts a second against MySQL.
  - The driver has since been fixed, and tested against a fake CLI that reproduces the problem; later runs will start with none.
- **One kind of outage:** a clean stop and restart of the MySQL container. A database that is slow, or one that drops some connections, is not tested, and nor are outages much longer than 30 s.
- **Statistics:** 20 runs with no failures show, at 95% confidence, that recovery fails less than 15% of the time (rule of three; test-plan §6).
- **One environment:** `benchmarking` on Railway, polled through the frontend's proxy. Production may connect to its database differently: `database/session.py` has an Azure token path for production.

Trial outages before the driver: [trial-2026-12-05/](trial-2026-12-05/README.md).
