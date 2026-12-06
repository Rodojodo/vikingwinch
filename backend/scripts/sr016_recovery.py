"""SR-016 recovery driver: stop the test database, restore it, time the API's recovery.

SR-016: after the database becomes reachable again following an outage, the API
shall serve requests successfully within 30 s without restarting the service.
Fit criterion (system requirements, strategy §5): requests during the outage get
the SR-008 response (503 with ``Retry-After: 5``), and the first successful
request after restoration comes within 30 s, with no restart, in 20 of 20 runs.

Each run, against a Railway test environment (``benchmarking`` by default):

1. Records the API container's uvicorn processes and the API's deployment.
2. Starts a probe inside the API container (over ``railway ssh``) that tries
   ``SELECT 1`` against MySQL every 0.5 s, through the API's own network route
   and settings, and polls ``/health`` every 0.5 s without waiting for earlier
   requests. Both are timestamped on this machine's clock, as they arrive.
3. Stops the MySQL deployment (Railway API ``deploymentStop``), waits 30 s, and
   restarts it (``deploymentRestart``). Railway's own status keeps saying
   SUCCESS while it is stopped, so the probe is what says when it is down and
   when it is back.
4. Keeps polling until the API answers 200 again, then records the processes
   and the deployment again.

A run passes when:

- every ``/health`` request sent while the probe saw the database down got a
  503 with ``Retry-After: 5``, however long it took (a 200 also counts: the
  database was reachable for that request);
- the first 200 comes at most 30 s after the probe first reached the database
  again;
- the API's main process (PID 1) and its deployment are unchanged. A worker
  that uvicorn replaces by itself is recorded, but allowed: only a restart that
  needs someone to step in counts against SR-016 (decision 2026-12-05).

Needs, from ``backend/``:

- Railway CLI 5 or later, for ``railway api``. The AUR package is stuck at
  4.43, so download 5.77.2 to ``~/.local/opt/railway-5.77.2/`` (see
  docs/testing/remaining-work.md §2.2), or pass ``--railway`` or set
  ``SR016_RAILWAY``.
- The ssh key loaded in the agent (``ssh-add``): each run opens three ssh
  sessions to the API container.

Then, one line each. ``--check`` tries every part once (CLI, deployment IDs,
ssh, the probe and the health check) without stopping anything:

    .venv/bin/python scripts/sr016_recovery.py --check
    .venv/bin/python scripts/sr016_recovery.py

Results go to docs/testing/results/sr016/<run id>/: health.csv, db.csv and
runs.csv, written as it goes, and summary.md, written at the end even if the
run stops early. If the driver stops while MySQL is stopped, it restarts MySQL
first. Exit status: 0 if every run passed, 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUT = BACKEND_DIR.parent / "docs" / "testing" / "results" / "sr016"
DEFAULT_RAILWAY = "~/.local/opt/railway-5.77.2/railway"
DEFAULT_HEALTH_URL = "https://vikingwinch-benchmarking.up.railway.app/api/health"

RECOVERY_LIMIT_S = 30.0  # SR-016: first success at most 30 s after the database is back
RETRY_AFTER = "5"  # SR-008
REFUSED_ENVIRONMENTS = {"production"}  # the driver stops the database: test environments only

PROBE_CONNECT_TIMEOUT_S = 1.0
PROBE_MARKER = "sr016-probe"  # in the probe's command line, so leftover probes can be counted

T = TypeVar("T")


# --- Remote scripts, run with the API container's Python over railway ssh ---------

PROBE_SCRIPT = r'''# sr016-probe
import asyncio, os, sys, time
import asyncmy

INTERVAL, TIMEOUT, LIFETIME = (float(arg) for arg in sys.argv[1:4])


def setting(*names):
    for name in names:
        if os.environ.get(name):
            return os.environ[name]
    return None


# The same settings and fallbacks as backend/database/session.py.
DB = dict(
    host=setting("DB_HOST", "MYSQLHOST", "MYSQL_HOST"),
    port=int(setting("DB_PORT", "MYSQLPORT", "MYSQL_PORT") or 3306),
    user=setting("DB_USER", "MYSQLUSER", "MYSQL_USER"),
    password=setting("DB_PASSWORD", "MYSQLPASSWORD", "MYSQL_PASSWORD") or "",
    database=setting("DB_NAME", "MYSQLDATABASE", "MYSQL_DATABASE"),
)


def say(line):
    try:
        print(line, flush=True)
    except BrokenPipeError:
        os._exit(0)


async def query():
    conn = await asyncmy.connect(connect_timeout=TIMEOUT, **DB)
    try:
        async with conn.cursor() as cursor:
            await cursor.execute("SELECT 1")
    finally:
        conn.close()


async def attempt(seq):
    start = time.monotonic()
    try:
        await asyncio.wait_for(query(), TIMEOUT * 2)
        result = "ok"
    except Exception as error:
        code = error.args[0] if error.args and isinstance(error.args[0], int) else ""
        result = f"fail {type(error).__name__}:{code}"
    say(f"db {seq} {time.monotonic() - start:.3f} {result}")


async def main():
    if not (DB["host"] and DB["user"] and DB["database"]):
        say("error no database settings in the environment")
        return
    say("ready")
    tasks = set()
    seq, next_at = 0, time.monotonic()
    end = next_at + LIFETIME
    while time.monotonic() < end:
        seq += 1
        task = asyncio.create_task(attempt(seq))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        next_at += INTERVAL
        await asyncio.sleep(max(0.0, next_at - time.monotonic()))


asyncio.run(main())
'''

PROCESSES_SCRIPT = r'''
import json, os

found = []
for entry in os.listdir("/proc"):
    if not entry.isdigit() or int(entry) == os.getpid():
        continue
    try:
        with open(f"/proc/{entry}/cmdline", "rb") as f:
            cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
        with open(f"/proc/{entry}/stat") as f:
            started = int(f.read().rsplit(")", 1)[1].split()[19])  # field 22: start time
    except (OSError, IndexError, ValueError):
        continue
    if entry == "1" or "uvicorn" in cmd or "spawn_main" in cmd or "sr016-probe" in cmd:
        found.append([int(entry), started, cmd[:200]])
print(json.dumps({"processes": found}))
'''


def remote_python(script: str, *args: object) -> str:
    """A remote shell command that runs ``script`` with the container's Python.

    base64 keeps the script free of quotes and newlines, so the whole command
    stays one string for ``railway ssh``.
    """
    encoded = base64.b64encode(script.encode()).decode()
    return " ".join([f'python -u -c "$(echo {encoded} | base64 -d)"', *(str(arg) for arg in args)])


# --- Railway CLI ---------------------------------------------------------------

def first_json(text: str) -> dict:
    """The first JSON object in CLI output that may carry notices before or after it."""
    start = text.find("{")
    if start < 0:
        raise ValueError(f"no JSON in output: {text.strip()[:200]!r}")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    return data


class Railway:
    def __init__(self, binary: str, environment: str):
        if environment in REFUSED_ENVIRONMENTS:
            raise ValueError(f"refusing to stop the database in {environment!r}: test environments only")
        self.binary = str(Path(binary).expanduser())
        self.environment = environment

    def command(self, *args: str) -> list[str]:
        return [self.binary, *args]

    def run(self, cmd: list[str], timeout: float = 90) -> str:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if done.returncode != 0:
            detail = (done.stderr or done.stdout).strip()[-300:]
            raise RuntimeError(f"railway {' '.join(cmd[1:3])} failed (exit {done.returncode}): {detail}")
        return done.stdout

    def version(self) -> tuple[int, ...]:
        match = re.search(r"(\d+)\.(\d+)\.(\d+)", self.run(self.command("--version")))
        if not match:
            raise RuntimeError("could not read the Railway CLI version")
        return tuple(int(part) for part in match.groups())

    def status_command(self, service: str) -> list[str]:
        return self.command("service", "status", "-s", service, "-e", self.environment, "--json")

    def deployment_id(self, service: str) -> str:
        data = first_json(self.run(self.status_command(service)))
        if data.get("name") != service or not data.get("deploymentId"):
            raise RuntimeError(f"unexpected status for {service}: {data}")
        return data["deploymentId"]

    def mutation_command(self, mutation: str, deployment_id: str) -> list[str]:
        query = f"mutation($id: String!) {{ {mutation}(id: $id) }}"
        return self.command("api", query, "--raw-var", f"id={deployment_id}")

    def deployment(self, mutation: str, deployment_id: str) -> None:
        """deploymentStop or deploymentRestart, by deployment ID (so it can't hit another environment)."""
        data = first_json(self.run(self.mutation_command(mutation, deployment_id)))
        if (data.get("data") or {}).get(mutation) is not True:
            raise RuntimeError(f"{mutation} did not succeed: {data}")

    def ssh(self, service: str, remote: str) -> list[str]:
        return self.command("ssh", "-s", service, "-e", self.environment, "--", remote)


# --- Samples and analysis (pure: tested in domain/test_recovery_sr016.py) -------

@dataclass
class HealthSample:
    run: int
    seq: int
    sent: float
    received: float | None  # None: no response within the timeout
    status: int | None
    retry_after: str = ""
    error: str = ""


@dataclass
class DbSample:
    run: int
    seq: int
    arrived: float
    duration: float
    ok: bool
    detail: str = ""

    @property
    def start(self) -> float:
        return self.arrived - self.duration


@dataclass(frozen=True)
class Processes:
    main: tuple[int, int] | None  # (pid, start time) of PID 1
    workers: frozenset[tuple[int, int]]
    probes: int = 0  # database probes still running, e.g. left over from an earlier run


def parse_probe_line(run: int, line: str, arrived: float) -> DbSample | None:
    parts = line.split()
    if len(parts) < 4 or parts[0] != "db":
        return None
    return DbSample(run, int(parts[1]), arrived, float(parts[2]), parts[3] == "ok", " ".join(parts[4:]))


def parse_processes(text: str) -> Processes:
    main = None
    workers = set()
    probes = 0
    for pid, started, cmd in first_json(text)["processes"]:
        if PROBE_MARKER in cmd:
            probes += 1
        elif pid == 1:
            main = (pid, started)
        elif "spawn_main" in cmd:
            workers.add((pid, started))
    return Processes(main, frozenset(workers), probes)


@dataclass
class Outage:
    down: float  # start of the first failed probe after the stop
    last_fail: float  # start of the last failed probe
    up: float | None  # start of the first successful probe after the last failure


def outage_window(db: list[DbSample], stop_sent: float) -> Outage | None:
    after = sorted((s for s in db if s.start >= stop_sent), key=lambda s: s.start)
    fails = [s for s in after if not s.ok]
    if not fails:
        return None
    last_fail = fails[-1].start
    up = next((s.start for s in after if s.ok and s.start > last_fail), None)
    return Outage(fails[0].start, last_fail, up)


def first_200_after(health: list[HealthSample], when: float) -> float | None:
    times = [h.received for h in health if h.status == 200 and h.received is not None and h.received >= when]
    return min(times, default=None)


def describe(sample: HealthSample) -> str:
    if sample.received is None:
        return "no response"
    if sample.status is None:
        return sample.error or "request failed"
    if sample.status == 503:
        return f"503 with Retry-After {sample.retry_after or 'missing'}"
    return str(sample.status)


@dataclass
class RunResult:
    run: int
    mysql_deployment: str
    stop_sent: float | None = None
    restart_sent: float | None = None
    db_down: float | None = None
    db_up: float | None = None
    first_200: float | None = None
    recovery_s: float | None = None
    all_200_after_s: float | None = None
    outage_requests: int = 0
    outage_503: int = 0
    outage_200: int = 0
    outage_bad: int = 0
    slowest_outage_response_s: float | None = None
    main_process_same: bool = False
    workers_replaced: int = 0
    api_deployment_same: bool = False
    probes_before: int = 0
    passed: bool = False
    reasons: list[str] = field(default_factory=list)

    @property
    def down_s(self) -> float | None:
        return None if self.db_down is None or self.db_up is None else self.db_up - self.db_down


def analyse_run(
    run: int,
    mysql_deployment: str,
    health: list[HealthSample],
    db: list[DbSample],
    stop_sent: float,
    restart_sent: float | None,
    before: Processes,
    after: Processes | None,
    api_before: str,
    api_after: str | None,
    aborted: str = "",
) -> RunResult:
    result = RunResult(run, mysql_deployment, stop_sent, restart_sent)
    reasons = result.reasons
    if aborted:
        reasons.append(aborted)

    outage = outage_window(db, stop_sent)
    if outage is None:
        reasons.append("the probe never saw the database down")
    else:
        result.db_down = outage.down
        result.db_up = outage.up
        during = [h for h in health if outage.down <= h.sent <= outage.last_fail]
        result.outage_requests = len(during)
        good_503 = [h for h in during if h.status == 503 and h.retry_after == RETRY_AFTER]
        result.outage_503 = len(good_503)
        result.outage_200 = sum(1 for h in during if h.status == 200)
        bad = [h for h in during if h not in good_503 and h.status != 200]
        result.outage_bad = len(bad)
        answered = [h.received - h.sent for h in during if h.received is not None and h.status is not None]
        result.slowest_outage_response_s = max(answered, default=None)
        if not during:
            reasons.append("no /health request was sent during the outage")
        if bad:
            counts = Counter(describe(h) for h in bad)
            reasons.append("outage requests without the SR-008 response: "
                           + ", ".join(f"{kind} ×{n}" for kind, n in counts.most_common()))
        if outage.up is None:
            reasons.append("the probe never reached the database again")
        else:
            result.first_200 = first_200_after(health, outage.up)
            if result.first_200 is None:
                reasons.append("no 200 after the database came back")
            else:
                result.recovery_s = result.first_200 - outage.up
                if result.recovery_s > RECOVERY_LIMIT_S:
                    reasons.append(f"first 200 came {result.recovery_s:.1f} s after the database was back "
                                   f"(limit {RECOVERY_LIMIT_S:.0f} s)")
                not_ok = [h.sent for h in health if h.sent >= stop_sent and h.status != 200]
                if not_ok:
                    stable = first_200_after([h for h in health if h.sent > max(not_ok)], outage.up)
                    if stable is not None:
                        result.all_200_after_s = stable - outage.up

    result.main_process_same = before.main is not None and after is not None and before.main == after.main
    if after is None:
        reasons.append("could not read the API's processes after the run")
    else:
        result.workers_replaced = len(after.workers - before.workers)
        if not result.main_process_same:
            reasons.append(f"the API's main process changed ({before.main} → {after.main}): the container restarted")
    result.api_deployment_same = api_after == api_before
    if api_after is not None and not result.api_deployment_same:
        reasons.append(f"the API's deployment changed ({api_before} → {api_after})")

    result.passed = not reasons
    return result


RUNS_HEADER = [
    "run", "mysql_deployment", "stop_sent_s", "restart_sent_s", "db_down_s", "db_up_s", "down_s",
    "first_200_s", "recovery_s", "all_200_after_s", "outage_requests", "outage_503", "outage_200",
    "outage_bad", "slowest_outage_response_s", "main_process_same", "workers_replaced",
    "api_deployment_same", "probes_before", "passed", "reasons",
]


def runs_row(r: RunResult) -> list[object]:
    def s(value: float | None) -> str:
        return "" if value is None else f"{value:.3f}"

    return [
        r.run, r.mysql_deployment, s(r.stop_sent), s(r.restart_sent), s(r.db_down), s(r.db_up), s(r.down_s),
        s(r.first_200), s(r.recovery_s), s(r.all_200_after_s), r.outage_requests, r.outage_503, r.outage_200,
        r.outage_bad, s(r.slowest_outage_response_s), r.main_process_same, r.workers_replaced,
        r.api_deployment_same, r.probes_before, r.passed, "; ".join(r.reasons),
    ]


@dataclass
class CampaignMeta:
    campaign_id: str
    started: str
    finished: str
    health_url: str
    environment: str
    db_service: str
    api_service: str
    down_s: float
    interval_s: float
    health_timeout_s: float
    railway_version: str
    target_runs: int
    stopped: str


def summary_markdown(meta: CampaignMeta, results: list[RunResult]) -> str:
    def s(value: float | None, digits: int = 1) -> str:
        return "–" if value is None else f"{value:.{digits}f}"

    passed = sum(r.passed for r in results)
    recoveries = [r.recovery_s for r in results if r.recovery_s is not None]
    slowest_503 = [r.slowest_outage_response_s for r in results if r.slowest_outage_response_s is not None]
    verdict = "pass" if passed == meta.target_runs == len(results) else "fail"
    lines = [
        f"# SR-016 recovery runs {meta.campaign_id}",
        "",
        "| Setting | Value |",
        "|---|---|",
        f"| Date | {meta.started} to {meta.finished} |",
        f"| Environment | Railway `{meta.environment}`: `{meta.db_service}` stopped (`deploymentStop`), "
        f"restarted {meta.down_s:.0f} s later (`deploymentRestart`); API `{meta.api_service}` |",
        f"| Health check | `{meta.health_url}` every {meta.interval_s} s, without waiting for earlier requests; "
        f"each waits up to {meta.health_timeout_s:.0f} s |",
        f"| Database probe | `SELECT 1` from inside the API container every {meta.interval_s} s, "
        f"{PROBE_CONNECT_TIMEOUT_S:.0f} s connect timeout, over `railway ssh` |",
        f"| Railway CLI | {meta.railway_version} |",
        f"| Run | {meta.stopped} |",
        "",
        f"**SR-016: {verdict}.** {passed} of {len(results)} runs passed (target: {meta.target_runs} of "
        f"{meta.target_runs}). Slowest recovery {s(max(recoveries, default=None))} s (limit "
        f"{RECOVERY_LIMIT_S:.0f} s). Slowest outage response {s(max(slowest_503, default=None))} s. "
        f"Workers replaced by uvicorn: {sum(r.workers_replaced for r in results)}. "
        f"Probes left over from earlier runs: {sum(r.probes_before for r in results)}.",
        "",
        "| Run | Database down (s) | Recovery (s) | All 200 after (s) | Outage requests | 503 | 200 | Other "
        "| Slowest outage response (s) | Main process same | Workers replaced | API deployment same | Pass | Reasons |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.run} | {s(r.down_s)} | {s(r.recovery_s)} | {s(r.all_200_after_s)} | {r.outage_requests} "
            f"| {r.outage_503} | {r.outage_200} | {r.outage_bad} | {s(r.slowest_outage_response_s)} "
            f"| {'yes' if r.main_process_same else '**no**'} | {r.workers_replaced} "
            f"| {'yes' if r.api_deployment_same else '**no**'} | {'yes' if r.passed else '**no**'} "
            f"| {'; '.join(r.reasons)} |")
    lines += [
        "",
        "Definitions, all on this machine's clock:",
        "",
        "- **Database down:** from the start of the first failed probe after the stop to the start of the",
        "  first successful probe after the last failure (\"the database is back\").",
        "- **Recovery:** from the database being back to the first 200 received. The probe runs every",
        f"  {meta.interval_s} s, so the database may have been back up to that much earlier.",
        "- **Outage requests:** `/health` requests sent while the probe saw the database down. Each must get",
        f"  a 503 with `Retry-After: {RETRY_AFTER}`, however long it takes; a 200 also counts. \"Other\" is anything",
        "  else, including no response.",
        "- **Main process same:** PID 1 in the API container (the uvicorn parent) has the same ID and start",
        "  time before and after, so the container did not restart. Workers replaced by uvicorn itself are",
        "  allowed (decision 2026-12-05).",
        "",
        "Raw data: `health.csv`, `db.csv`, `runs.csv`; ssh messages in `ssh.log`.",
        "",
    ]
    return "\n".join(lines)


# --- Driver -----------------------------------------------------------------------

class Fatal(Exception):
    """Stops the whole campaign."""


class RunAborted(Exception):
    """Ends one run early; it counts as failed."""


class Campaign:
    def __init__(self, args: argparse.Namespace, railway: Railway, out_dir: Path):
        self.args = args
        self.railway = railway
        self.out_dir = out_dir
        self.t0 = time.monotonic()
        self.wall0 = time.time()
        out_dir.mkdir(parents=True, exist_ok=True)
        self.files = {name: open(out_dir / f"{name}.csv", "w", newline="") for name in ("health", "db", "runs")}
        self.writers = {name: csv.writer(f) for name, f in self.files.items()}
        self.writers["health"].writerow(["run", "seq", "sent_s", "received_s", "duration_s", "status", "retry_after",
                                         "error"])
        self.writers["db"].writerow(["run", "seq", "arrived_s", "start_s", "duration_s", "ok", "detail"])
        self.writers["runs"].writerow(RUNS_HEADER)
        self.ssh_log = open(out_dir / "ssh.log", "a")
        self.probe_alive = False

    def now(self) -> float:
        return time.monotonic() - self.t0

    def wall(self, t: float | None = None) -> str:
        moment = self.wall0 + (self.now() if t is None else t)
        return datetime.fromtimestamp(moment, timezone.utc).isoformat(timespec="milliseconds")

    def write(self, name: str, row: list[object]) -> None:
        self.writers[name].writerow(row)
        self.files[name].flush()

    def close(self) -> None:
        for f in self.files.values():
            f.close()
        self.ssh_log.close()

    # ssh -------------------------------------------------------------------
    async def processes(self) -> Processes:
        cmd = self.railway.ssh(self.args.api_service, remote_python(PROCESSES_SCRIPT))
        done = await asyncio.to_thread(subprocess.run, cmd, stdout=subprocess.PIPE, stderr=self.ssh_log, text=True,
                                       timeout=120)
        if done.returncode != 0:
            raise RuntimeError(f"railway ssh to {self.args.api_service} failed (exit {done.returncode}); see ssh.log")
        return parse_processes(done.stdout)

    def probe_lifetime(self) -> float:
        """Long enough for one run; the probe then exits by itself, even if its ssh session is left open."""
        a = self.args
        return a.baseline + a.down + a.up_timeout + RECOVERY_LIMIT_S + 30 + a.settle + 60

    async def start_probe(self, run: int, samples: list[DbSample]) -> tuple[asyncio.subprocess.Process, asyncio.Task]:
        remote = remote_python(PROBE_SCRIPT, self.args.interval, PROBE_CONNECT_TIMEOUT_S, self.probe_lifetime())
        # Its own process group: the Railway CLI runs ssh as a child, which outlives the CLI if only the CLI is
        # stopped, and then keeps the probe running in the container (F-16).
        proc = await asyncio.create_subprocess_exec(*self.railway.ssh(self.args.api_service, remote),
                                                    stdout=asyncio.subprocess.PIPE, stderr=self.ssh_log,
                                                    start_new_session=True)
        ready: asyncio.Future[None] = asyncio.get_running_loop().create_future()

        async def read() -> None:
            assert proc.stdout is not None
            async for raw in proc.stdout:
                line = raw.decode(errors="replace").strip()
                if line == "ready":
                    self.probe_alive = True
                    ready.set_result(None)
                elif line.startswith("error") and not ready.done():
                    ready.set_exception(Fatal(f"database probe: {line}"))
                elif sample := parse_probe_line(run, line, self.now()):
                    samples.append(sample)
                    self.write("db", [run, sample.seq, f"{sample.arrived:.3f}", f"{sample.start:.3f}",
                                      f"{sample.duration:.3f}", sample.ok, sample.detail])
            self.probe_alive = False
            if not ready.done():
                ready.set_exception(Fatal("the database probe's ssh session ended before it started; "
                                          "is the ssh key loaded (ssh-add)? See ssh.log"))

        reader = asyncio.create_task(read())
        try:
            await asyncio.wait_for(ready, 120)
        except BaseException as error:
            await self.stop_probe(proc, reader)
            if isinstance(error, TimeoutError):
                raise Fatal("the database probe did not start within 120 s; see ssh.log") from None
            raise
        return proc, reader

    @staticmethod
    async def stop_probe(proc: asyncio.subprocess.Process, reader: asyncio.Task) -> None:
        """Stop the CLI and its ssh child together, which closes the session and ends the probe in the container."""

        def signal_group(sig: signal.Signals) -> None:
            try:
                os.killpg(proc.pid, sig)
            except ProcessLookupError:  # the whole group has already exited
                pass

        signal_group(signal.SIGTERM)
        try:
            await asyncio.wait_for(proc.wait(), 10)
        except TimeoutError:
            signal_group(signal.SIGKILL)
            await proc.wait()
        try:
            # Read to the end, so the pipe is closed before the event loop is.
            await asyncio.wait_for(reader, 5)
        except TimeoutError:
            pass

    # health ----------------------------------------------------------------
    async def poll_health(self, run: int, samples: list[HealthSample], stop: asyncio.Event) -> None:
        timeout = httpx.Timeout(self.args.health_timeout)
        async with httpx.AsyncClient(timeout=timeout, headers={"Cache-Control": "no-cache"}) as client:
            tasks: set[asyncio.Task] = set()
            seq, next_at = 0, self.now()
            while not stop.is_set():
                seq += 1
                task = asyncio.create_task(self.one_request(client, run, seq, samples))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
                next_at += self.args.interval
                try:
                    await asyncio.wait_for(stop.wait(), max(0.0, next_at - self.now()))
                except TimeoutError:
                    pass
            if tasks:
                await asyncio.gather(*tasks)

    async def one_request(self, client: httpx.AsyncClient, run: int, seq: int, samples: list[HealthSample]) -> None:
        sent = self.now()
        try:
            response = await client.get(self.args.health_url)
            sample = HealthSample(run, seq, sent, self.now(), response.status_code,
                                  response.headers.get("retry-after", ""))
        except httpx.TimeoutException:
            sample = HealthSample(run, seq, sent, None, None, error="timeout")
        except httpx.HTTPError as error:
            sample = HealthSample(run, seq, sent, self.now(), None, error=type(error).__name__)
        samples.append(sample)
        duration = "" if sample.received is None else f"{sample.received - sample.sent:.3f}"
        self.write("health", [run, seq, f"{sent:.3f}", "" if sample.received is None else f"{sample.received:.3f}",
                              duration, sample.status or "", sample.retry_after, sample.error])

    # one run ---------------------------------------------------------------
    async def wait_for(self, check: Callable[[], T | None], timeout: float) -> T | None:
        end = self.now() + timeout
        while self.now() < end:
            if (value := check()) is not None:
                return value
            if not self.probe_alive:
                raise RunAborted("the database probe's ssh session to the API container closed during the run")
            await asyncio.sleep(0.1)
        return None

    async def run_once(self, run: int) -> RunResult:
        rw, args = self.railway, self.args
        api_before = await asyncio.to_thread(rw.deployment_id, args.api_service)
        before = await self.processes()
        if before.probes:
            print(f"[sr016] run {run}: warning: {before.probes} database probe(s) from earlier runs still running",
                  file=sys.stderr, flush=True)
        mysql = await asyncio.to_thread(rw.deployment_id, args.db_service)
        health: list[HealthSample] = []
        db: list[DbSample] = []
        stop_sent: float = self.now()
        restart_sent: float | None = None
        stopped = restarted = False
        aborted = ""

        proc, reader = await self.start_probe(run, db)
        stop_polling = asyncio.Event()
        poller = asyncio.create_task(self.poll_health(run, health, stop_polling))
        try:
            await asyncio.sleep(args.baseline)
            if not health or not db or any(h.status != 200 for h in health) or not all(d.ok for d in db):
                raise Fatal(f"run {run}: the API or the database was not healthy before the outage")

            stop_sent = self.now()
            await asyncio.to_thread(rw.deployment, "deploymentStop", mysql)
            stopped = True
            print(f"[sr016] run {run}: MySQL stopped; restarting it in {args.down:.0f} s", flush=True)
            await asyncio.sleep(max(0.0, stop_sent + args.down - self.now()))

            restart_sent = self.now()
            await asyncio.to_thread(rw.deployment, "deploymentRestart", mysql)
            restarted = True

            def back() -> float | None:
                window = outage_window(db, stop_sent)
                return None if window is None else window.up

            up = await self.wait_for(back, args.up_timeout)
            if up is None:
                raise Fatal(f"MySQL did not come back within {args.up_timeout:.0f} s of the restart: "
                            "check it in the Railway dashboard, and redeploy it if needed")
            if await self.wait_for(lambda: first_200_after(health, up), RECOVERY_LIMIT_S + 30) is not None:
                await asyncio.sleep(args.settle)
        except RunAborted as error:
            aborted = str(error)
        finally:
            if stopped and not restarted:
                print("[sr016] restarting MySQL before stopping: please wait", flush=True)
                await asyncio.to_thread(rw.deployment, "deploymentRestart", mysql)
            stop_polling.set()
            await poller
            await self.stop_probe(proc, reader)

        after: Processes | None
        try:
            after = await self.processes()
        except RuntimeError as error:
            print(f"[sr016] run {run}: {error}", file=sys.stderr, flush=True)
            after = None
        api_after = await asyncio.to_thread(rw.deployment_id, args.api_service)
        result = analyse_run(run, mysql, health, db, stop_sent, restart_sent, before, after, api_before, api_after,
                             aborted)
        result.probes_before = before.probes
        return result


def checked_railway(args: argparse.Namespace) -> tuple[Railway, tuple[int, ...]]:
    railway = Railway(args.railway, args.environment)
    if not Path(railway.binary).exists():
        raise Fatal(f"no Railway CLI at {railway.binary}: see remaining-work.md §2.2, or pass --railway")
    version = railway.version()
    if version < (5,):
        raise Fatal(f"Railway CLI {'.'.join(map(str, version))} has no `railway api`: use 5 or later (--railway)")
    return railway, version


async def check(args: argparse.Namespace) -> int:
    """Try every part once, without stopping anything."""
    railway, version = checked_railway(args)
    print(f"[sr016] Railway CLI {'.'.join(map(str, version))}, environment {args.environment}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        runner = Campaign(args, railway, Path(tmp))
        try:
            for service in (args.api_service, args.db_service):
                print(f"[sr016] {service} deployment {railway.deployment_id(service)}", flush=True)
            processes = await runner.processes()
            print(f"[sr016] API main process {processes.main}, {len(processes.workers)} workers, "
                  f"{processes.probes} leftover probes", flush=True)
            health: list[HealthSample] = []
            db: list[DbSample] = []
            proc, reader = await runner.start_probe(0, db)
            stop = asyncio.Event()
            poller = asyncio.create_task(runner.poll_health(0, health, stop))
            await asyncio.sleep(args.baseline)
            stop.set()
            await poller
            await runner.stop_probe(proc, reader)
        except Exception:
            print((Path(tmp) / "ssh.log").read_text(), file=sys.stderr)
            raise
        finally:
            runner.close()
    healthy = sum(h.status == 200 for h in health)
    reached = sum(d.ok for d in db)
    print(f"[sr016] health checks: {healthy} of {len(health)} answered 200", flush=True)
    print(f"[sr016] database probe: {reached} of {len(db)} reached MySQL", flush=True)
    good = processes.main is not None and health and healthy == len(health) and db and reached == len(db)
    print(f"[sr016] check {'passed: ready for the runs' if good else 'FAILED'}", flush=True)
    return 0 if good else 1


async def campaign(args: argparse.Namespace) -> int:
    railway, version = checked_railway(args)

    campaign_id = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    out_dir = Path(args.out or DEFAULT_OUT / campaign_id).resolve()
    runner = Campaign(args, railway, out_dir)
    started = runner.wall()
    results: list[RunResult] = []
    stopped = "completed"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            first = await client.get(args.health_url)
        if first.status_code != 200:
            raise Fatal(f"{args.health_url} answered {first.status_code} before the first run")
        before = await runner.processes()
        print(f"[sr016] API main process {before.main}, {len(before.workers)} workers; "
              f"results in {out_dir}", flush=True)

        for run in range(1, args.runs + 1):
            result = await runner.run_once(run)
            results.append(result)
            runner.write("runs", runs_row(result))
            verdict = "pass" if result.passed else "FAIL: " + "; ".join(result.reasons)
            recovery = "–" if result.recovery_s is None else f"{result.recovery_s:.1f}"
            down = "–" if result.down_s is None else f"{result.down_s:.1f}"
            print(f"[sr016] run {run}/{args.runs}: {verdict} (database down {down} s, "
                  f"first 200 {recovery} s after it was back)", flush=True)
            if run < args.runs:
                await asyncio.sleep(args.pause)
    except (Fatal, RuntimeError, ValueError, subprocess.SubprocessError, httpx.HTTPError,
            asyncio.CancelledError, KeyboardInterrupt) as error:
        stopped = f"stopped early after {len(results)} runs: {error or type(error).__name__}"
        print(f"[sr016] {stopped}", file=sys.stderr, flush=True)
    finally:
        meta = CampaignMeta(
            campaign_id=campaign_id, started=started, finished=runner.wall(), health_url=args.health_url,
            environment=args.environment, db_service=args.db_service, api_service=args.api_service,
            down_s=args.down, interval_s=args.interval, health_timeout_s=args.health_timeout,
            railway_version=".".join(map(str, version)), target_runs=args.runs, stopped=stopped,
        )
        (out_dir / "summary.md").write_text(summary_markdown(meta, results))
        runner.close()
        print(f"[sr016] {sum(r.passed for r in results)} of {len(results)} runs passed; summary in "
              f"{out_dir / 'summary.md'}", flush=True)
    return 0 if stopped == "completed" and all(r.passed for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--down", type=float, default=30.0, help="seconds between stopping and restarting MySQL")
    parser.add_argument("--interval", type=float, default=0.5, help="seconds between health checks, and between probes")
    parser.add_argument("--health-url", default=DEFAULT_HEALTH_URL)
    parser.add_argument("--health-timeout", type=float, default=30.0)
    parser.add_argument("--environment", default="benchmarking")
    parser.add_argument("--db-service", default="MySQL")
    parser.add_argument("--api-service", default="fastAPI-preview")
    parser.add_argument("--railway", default=os.environ.get("SR016_RAILWAY", DEFAULT_RAILWAY),
                        help="Railway CLI 5 or later (default: %(default)s)")
    parser.add_argument("--out", help="results folder (default: docs/testing/results/sr016/<run id>)")
    parser.add_argument("--baseline", type=float, default=5.0, help="seconds of healthy polling before each stop")
    parser.add_argument("--settle", type=float, default=15.0, help="seconds of polling after the first 200")
    parser.add_argument("--up-timeout", type=float, default=180.0, help="seconds to wait for MySQL after a restart")
    parser.add_argument("--pause", type=float, default=10.0, help="seconds between runs")
    parser.add_argument("--check", action="store_true", help="try every part once, without stopping anything")
    args = parser.parse_args(argv)
    if args.environment in REFUSED_ENVIRONMENTS:
        parser.error(f"refusing to stop the database in {args.environment!r}: test environments only")
    if args.runs < 1 or args.down <= 0 or args.interval <= 0:
        parser.error("--runs, --down and --interval must be positive")
    try:
        return asyncio.run(check(args) if args.check else campaign(args))
    except Fatal as error:
        print(f"[sr016] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
