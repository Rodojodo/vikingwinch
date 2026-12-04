"""SR-003 schema inspection: foreign keys in the models, the migrations and a live DB.

SR-003: day-log and launch records shall reference existing squadron, winch and
operator entities. The strategy (§5) checks this by inspection: every
cross-table reference must be a foreign key, so the database itself rejects
orphans. This script lists each reference side by side for three sources, so
the inspection can be checked by someone else (test-plan §3):

  models      SQLAlchemy ``Base.metadata``
  migrations  the DDL Alembic would run for ``upgrade head`` (offline, MySQL dialect)
  live        the foreign keys a running database reports (optional)

The live column comes from either:

  --live-tsv FILE   the output of LIVE_FK_QUERY run inside Railway (no public
                    access needed; the usual way, see below), or
  --url URL         a database URL reachable from this machine.

Railway test environment ("benchmarking"), from ``backend/``. Step 1 runs the
read-only query inside the MySQL container over ``railway ssh``, so the
database stays private. ``railway ssh`` wraps ``ssh``, which hands the command
to the container's shell as one string: keep the whole remote command inside
one pair of single quotes, so the variables (and the password) expand only in
the container. Step 2 builds the report locally. Both are single lines:

    railway ssh -s MySQL -e benchmarking -- 'mysql -B -u "$MYSQLUSER" -p"$MYSQLPASSWORD" "$MYSQLDATABASE" -e "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME, COLUMN_NAME"' > ../docs/testing/results/sr003/live-fks.tsv

    .venv/bin/python scripts/sr003_fk_report.py --live-tsv ../docs/testing/results/sr003/live-fks.tsv --out ../docs/testing/results/sr003/fk-report-live.md

If step 1 fails, step 2 stops with an error rather than writing a report.

Exit status: 0 if every reference has a foreign key in every source checked,
1 otherwise. Limitation: the migrations reader sees FKs that a migration
creates (CREATE TABLE or ALTER TABLE ... ADD FOREIGN KEY), not ones it drops
by name; the live column catches a drop.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import sys
from contextlib import contextmanager
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, inspect  # noqa: E402

from database.base import Base  # noqa: E402
from domain.day_log.model import Day_Log  # noqa: E402,F401
from domain.launch.model import Launch  # noqa: E402,F401
from domain.operator.model import Operator  # noqa: E402,F401
from domain.squadron.model import Squadron  # noqa: E402,F401
from domain.winch.model import Winch  # noqa: E402,F401

# Every cross-table reference held by a day_log or launches row, and the
# entity it must point at. day_log.trainee holds an operator service number.
REFERENCES: dict[tuple[str, str], tuple[str, str]] = {
    ("day_log", "squadron_id"): ("squadrons", "id"),
    ("day_log", "winch_id"): ("winches", "id"),
    ("day_log", "operator_sn"): ("operators", "service_no"),
    ("day_log", "trainee"): ("operators", "service_no"),
    ("launches", "squadron_id"): ("squadrons", "id"),
    ("launches", "winch_id"): ("winches", "id"),
    ("launches", "operator_sn"): ("operators", "service_no"),
}
TABLES = sorted({table for table, _ in REFERENCES})

# Run inside the database (e.g. over ``railway ssh``) to list its foreign keys.
# Its tab-separated output (``mysql -B``) is what --live-tsv reads.
LIVE_FK_QUERY = (
    "SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME "
    "FROM information_schema.KEY_COLUMN_USAGE "
    "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL "
    "ORDER BY TABLE_NAME, COLUMN_NAME"
)

# A foreign key as (table, column, referred table, referred column).
ForeignKey = tuple[str, str, str, str]

_IDENT = r"`?(\w+)`?"
_CREATE_TABLE = re.compile(r"CREATE TABLE " + _IDENT + r" \((.*?)\n\)", re.DOTALL)
_INLINE_FK = re.compile(r"FOREIGN KEY\s*\(" + _IDENT + r"\) REFERENCES " + _IDENT + r" \(" + _IDENT + r"\)")
_ALTER_ADD_FK = re.compile(
    r"ALTER TABLE " + _IDENT + r" ADD (?:CONSTRAINT " + _IDENT + r" )?FOREIGN KEY\s*\("
    + _IDENT + r"\) REFERENCES " + _IDENT + r" \(" + _IDENT + r"\)"
)


def model_fks() -> set[ForeignKey]:
    found: set[ForeignKey] = set()
    for table_name in TABLES:
        for fk in Base.metadata.tables[table_name].foreign_keys:
            found.add((table_name, fk.parent.name, fk.column.table.name, fk.column.name))
    return found


@contextmanager
def _offline_env():
    """Placeholder DB settings for alembic/env.py, restored afterwards.

    Offline mode connects to nothing; env.py only needs a well-formed MySQL URL
    to pick the dialect, and a password so it never asks Azure for a token.
    """
    placeholders = {
        "DB_USER": "offline",
        "DB_PASSWORD": "offline",
        "DB_HOST": "offline",
        "DB_PORT": "3306",
        "DB_NAME": "offline",
    }
    saved = {name: os.environ.get(name) for name in placeholders}
    os.environ.update(placeholders)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def migration_ddl() -> str:
    """The SQL ``alembic upgrade head --sql`` would run, as a string."""
    buffer = io.StringIO()
    # No config file: env.py then leaves logging alone (fileConfig is skipped).
    config = Config(output_buffer=buffer)
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    with _offline_env():
        command.upgrade(config, "head", sql=True)
    return buffer.getvalue()


def parse_fks(ddl: str) -> set[ForeignKey]:
    found: set[ForeignKey] = set()
    for table, body in _CREATE_TABLE.findall(ddl):
        for column, ref_table, ref_column in _INLINE_FK.findall(body):
            found.add((table, column, ref_table, ref_column))
    for table, _name, column, ref_table, ref_column in _ALTER_ADD_FK.findall(ddl):
        found.add((table, column, ref_table, ref_column))
    return found


def migration_fks() -> set[ForeignKey]:
    return parse_fks(migration_ddl())


def normalise_url(url: str) -> str:
    """Railway gives ``mysql://...``; SQLAlchemy needs a driver name."""
    if url.startswith("mysql://"):
        return "mysql+mysqlconnector://" + url[len("mysql://"):]
    return url


def live_fks(url: str) -> set[ForeignKey]:
    engine = create_engine(normalise_url(url))
    try:
        inspector = inspect(engine)
        found: set[ForeignKey] = set()
        for table_name in TABLES:
            for fk in inspector.get_foreign_keys(table_name):
                for column, ref_column in zip(fk["constrained_columns"], fk["referred_columns"]):
                    found.add((table_name, column, fk["referred_table"], ref_column))
        return found
    finally:
        engine.dispose()


def parse_live_tsv(text: str) -> set[ForeignKey]:
    """Foreign keys from LIVE_FK_QUERY's tab-separated output.

    The header row and any line that is not four tab-separated fields (CLI
    banners, warnings) are skipped.
    """
    found: set[ForeignKey] = set()
    for line in text.splitlines():
        fields = [field.strip() for field in line.split("\t")]
        if len(fields) != 4 or fields[0].upper() == "TABLE_NAME":
            continue
        table, column, ref_table, ref_column = fields
        found.add((table, column, ref_table, ref_column))
    return found


def report(sources: dict[str, set[ForeignKey] | None]) -> tuple[str, bool]:
    """A markdown table of every reference against every source, and whether all pass."""
    names = list(sources)
    lines = [
        "| Reference | Must point at | " + " | ".join(names) + " |",
        "|---|---|" + "---|" * len(names),
    ]
    ok = True
    for (table, column), (ref_table, ref_column) in REFERENCES.items():
        cells = []
        for name in names:
            fks = sources[name]
            if fks is None:
                cells.append("not checked")
            elif (table, column, ref_table, ref_column) in fks:
                cells.append("FK")
            else:
                cells.append("**missing**")
                ok = False
        lines.append(f"| `{table}.{column}` | `{ref_table}.{ref_column}` | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n", ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    live = parser.add_mutually_exclusive_group()
    live.add_argument(
        "--url",
        default=os.getenv("SR003_DATABASE_URL"),
        help="Database URL for the live column (default: $SR003_DATABASE_URL).",
    )
    live.add_argument(
        "--live-tsv",
        type=Path,
        help="File holding the tab-separated output of LIVE_FK_QUERY, run inside the database.",
    )
    parser.add_argument("--out", type=Path, help="Also write the report to this file.")
    args = parser.parse_args(argv)

    # An empty live source must fail loudly, not report "not checked" as if it ran.
    if args.live_tsv is not None:
        try:
            live_source = parse_live_tsv(args.live_tsv.read_text())
        except OSError as exc:
            parser.error(f"cannot read --live-tsv file: {exc}")
        if not live_source:
            parser.error(
                f"no foreign keys found in {args.live_tsv}. Is it the output of LIVE_FK_QUERY "
                "(did the railway ssh command fail)?"
            )
        live_label = f"`{args.live_tsv.name}` (LIVE_FK_QUERY output)"
    elif args.url is not None:
        if not args.url.strip():
            # e.g. --url "$MYSQL_PUBLIC_URL" when the variable is unset.
            parser.error(
                "--url is empty. Is the variable set in this environment? "
                "MYSQL_PUBLIC_URL only exists when the MySQL service has a public TCP proxy."
            )
        live_source = live_fks(args.url)
        live_label = "a database URL"  # never print the URL: it holds the password
    else:
        live_source = None
        live_label = "not checked (no --live-tsv or --url)"

    sources = {
        "models": model_fks(),
        "migrations": migration_fks(),
        "live": live_source,
    }
    table, ok = report(sources)
    text = (
        "# SR-003 foreign-key inspection\n\n"
        + f"Live column source: {live_label}.\n\n"
        + table
        + "\nResult: " + ("PASS, every reference is a foreign key in every source checked." if ok
                         else "FAIL, at least one reference has no foreign key.") + "\n"
    )
    print(text, end="")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
