"""SR-016 recovery driver (scripts/sr016_recovery.py): the parts that need no Railway.

The analysis decides each run's verdict, so it is tested on made-up timelines
against the fit criterion: outage requests get a 503 with Retry-After: 5 (slow
is fine), the first 200 comes at most 30 s after the database is back, and the
API's main process and deployment don't change (a replaced worker is fine).
The two remote scripts are run here through the same shell command the API
container gets, with the probe pointed at a closed port.
"""

from __future__ import annotations

import csv
import http.server
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from scripts import sr016_recovery as sr016
from scripts.sr016_recovery import DbSample, HealthSample, Processes

BEFORE = Processes((1, 500), frozenset({(7, 600), (8, 600)}))
DOWN, UP = 10.0, 40.0  # the probe sees the database down from 10 s, back from 40 s


def probe(down: float = DOWN, up: float | None = UP, end: float = 60.0) -> list[DbSample]:
    samples = []
    for i in range(int(end / 0.5)):
        start = i * 0.5
        ok = start < down or (up is not None and start >= up)
        duration = 0.01 if ok else 1.0
        samples.append(DbSample(1, i, start + duration, duration, ok))
    return samples


def polls(during=lambda sent: (503, sent + 0.1, "5"), recovered_at: float = 40.5, end: float = 60.0):
    """A /health request every 0.5 s: 200 before the outage, `during` in it, 200 from `recovered_at`."""
    samples = []
    for i in range(int(end / 0.5)):
        sent = i * 0.5
        if sent < DOWN or sent >= recovered_at:
            status, received, retry = 200, sent + 0.1, ""
        else:
            status, received, retry = during(sent)
        samples.append(HealthSample(1, i, sent, received, status, retry))
    return samples


def analyse(health=None, db=None, after: Processes | None = BEFORE, api_after: str | None = "api-1", aborted=""):
    return sr016.analyse_run(1, "mysql-1", polls() if health is None else health, probe() if db is None else db,
                             stop_sent=9.0, restart_sent=39.0, before=BEFORE, after=after, api_before="api-1",
                             api_after=api_after, aborted=aborted)


# --- analysis --------------------------------------------------------------------

def test_clean_outage_passes_with_the_recovery_measured_from_the_database_coming_back():
    result = analyse()
    assert result.passed, result.reasons
    assert (result.db_down, result.db_up, result.down_s) == (DOWN, UP, 30.0)
    # requests sent 10.0 … 39.5 s (the last failed probe started at 39.5 s)
    assert (result.outage_requests, result.outage_503, result.outage_bad) == (60, 60, 0)
    assert result.first_200 == pytest.approx(40.6)
    assert result.recovery_s == pytest.approx(0.6)
    assert result.all_200_after_s == pytest.approx(0.6)


def test_a_503_after_ten_seconds_still_counts_as_the_sr008_response():
    # Decision 2026-12-05: any response counts, however slow.
    result = analyse(polls(during=lambda sent: (503, sent + 10.0, "5")))
    assert result.passed, result.reasons
    assert result.slowest_outage_response_s == pytest.approx(10.0)


def test_a_200_during_the_outage_counts():
    # A request that waited until the database came back, then succeeded.
    result = analyse(polls(during=lambda sent: (200, UP + 0.2, "") if sent >= 39.0 else (503, sent + 0.1, "5")))
    assert result.passed, result.reasons
    assert result.outage_200 == 2


@pytest.mark.parametrize(
    ("during", "expected"),
    [
        pytest.param(lambda sent: (None, None, ""), "no response", id="no response within the timeout"),
        pytest.param(lambda sent: (502, sent + 0.1, ""), "502", id="proxy error"),
        pytest.param(lambda sent: (503, sent + 0.1, ""), "503 with Retry-After missing", id="no Retry-After"),
        pytest.param(lambda sent: (503, sent + 0.1, "30"), "503 with Retry-After 30", id="wrong Retry-After"),
    ],
)
def test_outage_requests_without_the_sr008_response_fail_the_run(during, expected):
    result = analyse(polls(during=during))
    assert not result.passed
    assert result.outage_bad == 60
    assert f"{expected} ×60" in result.reasons[0]


def test_one_bad_outage_response_is_enough_to_fail():
    result = analyse(polls(during=lambda sent: (None, None, "") if sent == 20.0 else (503, sent + 0.1, "5")))
    assert not result.passed
    assert result.outage_bad == 1


@pytest.mark.parametrize(("first_200", "passed"), [(UP + 30.0, True), (UP + 30.1, False)])
def test_recovery_limit_is_30_seconds_inclusive(first_200, passed):
    health = [h for h in polls(recovered_at=1000.0) if h.sent < UP]  # 503s until the database is back
    health.append(HealthSample(1, 999, first_200 - 0.1, first_200, 200))
    result = analyse(health)
    assert result.recovery_s == pytest.approx(first_200 - UP)
    assert result.passed is passed


def test_no_200_after_the_database_returns_fails():
    result = analyse(polls(recovered_at=1000.0))
    assert not result.passed
    assert "no 200 after the database came back" in result.reasons


def test_a_worker_replaced_by_uvicorn_is_recorded_but_allowed():
    after = Processes((1, 500), frozenset({(7, 600), (9, 900)}))
    result = analyse(after=after)
    assert result.passed, result.reasons
    assert result.workers_replaced == 1


@pytest.mark.parametrize(
    ("after", "api_after", "reason"),
    [
        pytest.param(Processes((1, 501), BEFORE.workers), "api-1", "main process changed", id="container restarted"),
        pytest.param(BEFORE, "api-2", "deployment changed", id="API redeployed"),
        pytest.param(None, "api-1", "could not read", id="processes unreadable"),
    ],
)
def test_a_restarted_api_fails_the_run(after, api_after, reason):
    result = analyse(after=after, api_after=api_after)
    assert not result.passed
    assert any(reason in r for r in result.reasons)


def test_a_run_where_the_probe_never_saw_the_outage_fails():
    result = analyse(db=probe(down=1000.0, up=None))
    assert not result.passed
    assert result.reasons == ["the probe never saw the database down"]


def test_a_database_that_never_comes_back_fails():
    result = analyse(db=probe(up=None))
    assert not result.passed
    assert "the probe never reached the database again" in result.reasons


def test_an_aborted_run_fails_with_its_reason():
    result = analyse(aborted="the database probe's ssh session closed")
    assert not result.passed
    assert result.reasons[0] == "the database probe's ssh session closed"


def test_flapping_probe_uses_the_last_failure_for_the_return():
    db = probe()
    db[50] = DbSample(1, 50, 25.01, 0.01, True)  # one lucky probe mid-outage, at 25 s
    result = analyse(db=db)
    assert result.db_up == UP
    assert result.passed, result.reasons


def test_summary_states_the_verdict_against_the_target():
    meta = sr016.CampaignMeta(
        campaign_id="x", started="a", finished="b", health_url="u", environment="benchmarking",
        db_service="MySQL", api_service="api", down_s=30, interval_s=0.5, health_timeout_s=30,
        railway_version="5.77.2", target_runs=2, stopped="completed",
    )
    good = analyse()
    assert "**SR-016: pass.** 2 of 2 runs passed" in sr016.summary_markdown(meta, [good, good])
    assert "**SR-016: fail.** 1 of 1 runs passed (target: 2 of 2)" in sr016.summary_markdown(meta, [good])
    bad = analyse(after=None)
    text = sr016.summary_markdown(meta, [good, bad])
    assert "1 of 2 runs passed" in text and "could not read" in text


# --- Railway commands ------------------------------------------------------------

def test_refuses_production():
    with pytest.raises(ValueError, match="test environments only"):
        sr016.Railway("railway", "production")
    with pytest.raises(SystemExit):
        sr016.main(["--environment", "production"])


def test_commands_name_the_environment_or_a_deployment_id():
    rw = sr016.Railway("/opt/railway", "benchmarking")
    assert rw.status_command("MySQL") == [
        "/opt/railway", "service", "status", "-s", "MySQL", "-e", "benchmarking", "--json"]
    assert rw.mutation_command("deploymentStop", "abc-123") == [
        "/opt/railway", "api", "mutation($id: String!) { deploymentStop(id: $id) }", "--raw-var", "id=abc-123"]
    assert rw.ssh("fastAPI-preview", "echo hi") == [
        "/opt/railway", "ssh", "-s", "fastAPI-preview", "-e", "benchmarking", "--", "echo hi"]


def test_first_json_skips_cli_notices():
    text = 'New version available\n{\n  "data": {"deploymentStop": true}\n}\n\nThis session is missing tooling\n'
    assert sr016.first_json(text) == {"data": {"deploymentStop": True}}
    with pytest.raises(ValueError):
        sr016.first_json("no json here")


def test_parse_probe_line():
    assert sr016.parse_probe_line(3, "db 7 0.012 ok", 5.0) == DbSample(3, 7, 5.0, 0.012, True, "")
    failed = sr016.parse_probe_line(3, "db 8 1.001 fail OperationalError:2003", 6.0)
    assert failed is not None and not failed.ok and failed.detail == "OperationalError:2003"
    assert failed.start == pytest.approx(4.999)
    assert sr016.parse_probe_line(3, "ready", 1.0) is None


# --- the remote scripts, run locally through the same shell command ---------------

def run_remote(command: str, env: dict[str, str], timeout: float = 20) -> str:
    path = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("DB_", "MYSQL"))}
    done = subprocess.run(["sh", "-c", command], env={**clean, "PATH": path, **env}, capture_output=True,
                          text=True, timeout=timeout)
    assert done.returncode == 0, done.stderr
    return done.stdout


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_probe_reports_each_failed_attempt_when_the_database_is_unreachable():
    env = {"DB_HOST": "127.0.0.1", "DB_PORT": str(closed_port()), "DB_USER": "u", "DB_NAME": "d"}
    out = run_remote(sr016.remote_python(sr016.PROBE_SCRIPT, 0.2, 0.5, 1.0), env).splitlines()
    assert out[0] == "ready"
    samples = [sr016.parse_probe_line(1, line, 0.0) for line in out[1:]]
    assert len(samples) >= 3
    assert all(s is not None and not s.ok and s.detail == "OperationalError:2003" for s in samples)


def test_probe_says_so_when_the_container_has_no_database_settings():
    out = run_remote(sr016.remote_python(sr016.PROBE_SCRIPT, 0.2, 0.5, 1.0), {})
    assert out.strip() == "error no database settings in the environment"


@pytest.mark.skipif(not Path("/proc/1/stat").exists(), reason="needs Linux /proc")
def test_process_snapshot_reads_pid_1():
    processes = sr016.parse_processes(run_remote(sr016.remote_python(sr016.PROCESSES_SCRIPT), {}))
    assert processes.main is not None and processes.main[0] == 1


# --- the whole driver, against a fake Railway CLI, probe and API -------------------

FAKE_RAILWAY = r"""#!/bin/sh
# Stands in for the Railway CLI: "stopping MySQL" creates $FAKE_STATE/stopped.
case "$1" in
  --version) echo "railway 5.77.2" ;;
  service) echo "New version available"; echo "{\"name\": \"$4\", \"deploymentId\": \"dep-$4\", \"status\": \"SUCCESS\"}" ;;
  api)
    case "$2" in
      *deploymentStop*) touch "$FAKE_STATE/stopped"; echo '{"data": {"deploymentStop": true}}' ;;
      *deploymentRestart*) rm -f "$FAKE_STATE/stopped"; echo '{"data": {"deploymentRestart": true}}' ;;
    esac ;;
  ssh) shift 6; sh -c "$1" ;;  # a child process, as the real CLI runs ssh: stopping the CLI alone leaves it
esac
"""

FAKE_PROBE = r"""# sr016-probe
import os, sys, time
interval, lifetime = float(sys.argv[1]), float(sys.argv[3])
stopped = os.path.join(os.environ["FAKE_STATE"], "stopped")
print("ready", flush=True)
end, seq = time.monotonic() + lifetime, 0
while time.monotonic() < end:
    seq += 1
    print(f"db {seq} 0.050 fail OperationalError:2003" if os.path.exists(stopped) else f"db {seq} 0.005 ok", flush=True)
    time.sleep(interval)
"""


@pytest.fixture
def fake_railway(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    railway = tmp_path / "railway"
    railway.write_text(FAKE_RAILWAY)
    railway.chmod(0o755)
    monkeypatch.setenv("FAKE_STATE", str(state))
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(sr016, "PROBE_SCRIPT", FAKE_PROBE)

    class FakeApi(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            down = (state / "stopped").exists()
            self.send_response(503 if down else 200)
            if down:
                self.send_header("Retry-After", "5")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield state, [
        "--railway", str(railway), "--health-url", f"http://127.0.0.1:{server.server_address[1]}/health",
        "--api-service", "api", "--interval", "0.1", "--baseline", "0.5", "--settle", "0.3", "--pause", "0.1",
    ]
    server.shutdown()
    server.server_close()


@pytest.mark.skipif(not Path("/proc/1/stat").exists(), reason="needs Linux /proc")
def test_whole_driver_against_fakes(fake_railway, tmp_path):
    state, common = fake_railway
    assert sr016.main([*common, "--check"]) == 0

    out = tmp_path / "out"
    assert sr016.main([*common, "--runs", "2", "--down", "1", "--out", str(out)]) == 0
    assert "**SR-016: pass.** 2 of 2 runs passed" in (out / "summary.md").read_text()
    runs = list(csv.DictReader((out / "runs.csv").read_text().splitlines()))
    assert [r["passed"] for r in runs] == ["True", "True"]
    assert all(float(r["down_s"]) == pytest.approx(1.0, abs=0.5) for r in runs)
    assert all(r["probes_before"] == "0" for r in runs)  # each run's probe was stopped
    statuses = {row["status"] for row in csv.DictReader((out / "health.csv").read_text().splitlines())}
    assert {"200", "503"} <= statuses
    assert not (state / "stopped").exists()  # MySQL left running


@pytest.mark.skipif(not Path("/proc/1/stat").exists(), reason="needs Linux /proc")
def test_driver_restarts_mysql_if_it_stops_during_the_outage(fake_railway, tmp_path, monkeypatch):
    state, common = fake_railway

    def failing_print(*args, **kwargs):
        if args and "MySQL stopped" in str(args[0]):
            raise RuntimeError("simulated failure during the outage")

    monkeypatch.setattr(sr016, "print", failing_print, raising=False)
    out = tmp_path / "out"
    assert sr016.main([*common, "--runs", "1", "--down", "1", "--out", str(out)]) == 1
    assert not (state / "stopped").exists()  # restarted before the driver stopped
    assert "stopped early after 0 runs: simulated failure" in (out / "summary.md").read_text()
