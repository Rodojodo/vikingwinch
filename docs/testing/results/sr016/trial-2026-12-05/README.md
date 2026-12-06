# SR-016 trial outages, 2026-12-05

Two outages caused by hand on the Railway `benchmarking` environment, used to design the driver (`backend/scripts/sr016_recovery.py`). They are not SR-016 results: there is one run of each kind, and the time the database came back was not observed.

In both trials, `/health` was polled from this machine through the frontend's `/api` proxy, one request after another, with curl giving up after 10 s:

    bash -c 'while true; do printf "%s " "$(date +%T.%3N)"; curl -s -o /dev/null -m 10 -w "%{http_code} %{time_total}s\n" https://vikingwinch-benchmarking.up.railway.app/api/health; sleep 0.5; done'

Each line's timestamp is when the request was sent, local time (UTC+0).

## 1. MySQL restart (`railway restart`), 17:57

`railway restart -s MySQL -y` (CLI 4.43). The restart worked, but the CLI then waited for MySQL to report "healthy", which never happened, and had to be stopped with Ctrl-C.

| From | To | Responses |
|---|---|---|
| | 17:57:22.065 | 200 |
| 17:57:22.673 | 17:57:27.502 | 503 ×9, 0.08–0.12 s each |
| 17:57:28.100 | 17:58:30.468 | 200 ×about 100, 0.08–0.12 s each |

The outage, as seen by `/health`, lasted about 6 s. The first 200 came 5.4 s after the first 503, so recovery took at most 5.4 s, against the 30 s limit. Every outage request got a fast 503, and none got a 502.

## 2. MySQL stopped for 30 s (Railway API), 18:15

With CLI 5.77.2 (`railway api`; the AUR package is stuck at 4.43). One line, timestamped:

    date +%T.%3N; rw5 api 'mutation($id: String!) { deploymentStop(id: $id) }' --var id=5c429181-…; date +%T.%3N; railway service status -s MySQL -e benchmarking --json; sleep 30; date +%T.%3N; rw5 api 'mutation($id: String!) { deploymentRestart(id: $id) }' --var id=5c429181-…; date +%T.%3N; railway service status -s MySQL -e benchmarking --json

| Time | Command | Result |
|---|---|---|
| 18:15:55.186 | `deploymentStop` | `true` (returned by 18:15:56.011) |
| 18:15:56.011 | status | `SUCCESS`, `"stopped": false` |
| 18:16:26.741 | `deploymentRestart` | `true` (returned by 18:16:28.278) |
| 18:16:28.278 | status | `SUCCESS`, `"stopped": false` |

| Sent | Response |
|---|---|
| until 18:15:55.146 | 200 |
| 18:15:55.779 to 18:15:57.574 | 503 ×4, 0.08–0.10 s each |
| 18:15:58.183, 18:16:08.690, 18:16:19.197 | **no response within 10 s** ×3 |
| 18:16:29.705 | 503, 0.12 s |
| 18:16:30.330 to 18:17:49.903 | 200 ×about 130, 0.08–0.14 s each |

The first 200 came 3.6 s after the restart was sent. The deployment ID was the same afterwards (5c429181-…).

## What the trials showed

- **Stopping and restarting through Railway's API works, and is scriptable.** `deploymentStop` and `deploymentRestart` take the deployment ID, so they can't hit another environment. The restart brings back the same deployment.
- **Railway's status doesn't show the stop.** It said `SUCCESS` and `"stopped": false` while MySQL was down, so the driver has to observe the database itself. It does this with a probe inside the API container.
- **Requests hang while MySQL is fully gone (F-15).** A stopped database at first refuses connections (fast 503s). Once it has gone, each connection attempt waits for `asyncmy`'s default 10 s connect timeout, because `database/session.py` sets none. In the container's Python 3.11 that timeout should become the usual 503, just after the 10 s, which curl's 10 s limit cut off. The driver waits up to 30 s per request to confirm it. A late 503 still counts as the SR-008 response (decision 2026-12-05).
- **A sequential poll misses time.** The three hung requests left a 30 s gap with no polls. The driver sends a request every 0.5 s without waiting for earlier ones.
- **The API has 2 uvicorn workers** under one parent process (PID 1, checked over `railway ssh`). The driver checks that PID 1 is unchanged, which shows the container did not restart.
