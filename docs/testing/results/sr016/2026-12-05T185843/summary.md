# SR-016 recovery runs 2026-12-05T185843

| Setting | Value |
|---|---|
| Date | 2026-12-05T18:58:43.126+00:00 to 2026-12-05T19:27:25.936+00:00 |
| Environment | Railway `benchmarking`: `MySQL` stopped (`deploymentStop`), restarted 30 s later (`deploymentRestart`); API `fastAPI-preview` |
| Health check | `https://vikingwinch-benchmarking.up.railway.app/api/health` every 0.5 s, without waiting for earlier requests; each waits up to 30 s |
| Database probe | `SELECT 1` from inside the API container every 0.5 s, 1 s connect timeout, over `railway ssh` |
| Railway CLI | 5.77.2 |
| Run | completed |

**SR-016: pass.** 20 of 20 runs passed (target: 20 of 20). Slowest recovery 0.1 s (limit 30 s). Slowest outage response 18.6 s. Workers replaced by uvicorn: 0. Probes left over from earlier runs: 70.

| Run | Database down (s) | Recovery (s) | All 200 after (s) | Outage requests | 503 | 200 | Other | Slowest outage response (s) | Main process same | Workers replaced | API deployment same | Pass | Reasons |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 32.5 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 15.6 | yes | 0 | yes | yes |  |
| 2 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.2 | yes | 0 | yes | yes |  |
| 3 | 33.0 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 12.2 | yes | 0 | yes | yes |  |
| 4 | 32.5 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 5 | 33.1 | 0.0 | 0.0 | 66 | 66 | 0 | 0 | 10.2 | yes | 0 | yes | yes |  |
| 6 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 18.6 | yes | 0 | yes | yes |  |
| 7 | 33.0 | 0.1 | 0.1 | 65 | 65 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 8 | 33.0 | 0.0 | 0.0 | 66 | 66 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 9 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.2 | yes | 0 | yes | yes |  |
| 10 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 11 | 33.0 | 0.0 | 0.0 | 66 | 66 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 12 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 13 | 33.0 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 14 | 33.0 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 15 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 16 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 17 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 10.3 | yes | 0 | yes | yes |  |
| 18 | 33.0 | 0.0 | 0.0 | 64 | 64 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 19 | 33.0 | 0.0 | 0.0 | 66 | 66 | 0 | 0 | 10.1 | yes | 0 | yes | yes |  |
| 20 | 33.0 | 0.0 | 0.0 | 65 | 65 | 0 | 0 | 15.3 | yes | 0 | yes | yes |  |

Definitions, all on this machine's clock:

- **Database down:** from the start of the first failed probe after the stop to the start of the
  first successful probe after the last failure ("the database is back").
- **Recovery:** from the database being back to the first 200 received. The probe runs every
  0.5 s, so the database may have been back up to that much earlier.
- **Outage requests:** `/health` requests sent while the probe saw the database down. Each must get
  a 503 with `Retry-After: 5`, however long it takes; a 200 also counts. "Other" is anything
  else, including no response.
- **Main process same:** PID 1 in the API container (the uvicorn parent) has the same ID and start
  time before and after, so the container did not restart. Workers replaced by uvicorn itself are
  allowed (decision 2026-12-05).

Raw data: `health.csv`, `db.csv`, `runs.csv`; ssh messages in `ssh.log`.
