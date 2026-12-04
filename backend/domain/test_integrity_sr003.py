"""SR-003: day-log and launch records reference existing squadron, winch and
operator entities (schema inspection, strategy §5).

Fit criterion (test-plan §1): every cross-table reference has a foreign key in
the models, the migrations and live MySQL. The live column needs the Railway
test environment, so ``scripts/sr003_fk_report.py`` is run there by hand
(test-plan §5); these tests cover the models and the migrations on every PR,
and run the same script against a local SQLite file to show it works.

``day_log.trainee`` holds an operator service number but has no foreign key
(finding F-07), so its rows are ``xfail(strict=True)`` until a migration adds
one.

The orphan-insert tests show the conftest FK pragma (test-plan §4) works: the
test database now rejects what MySQL rejects.
"""

from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from database.base import Base
from domain.day_log.model import Day_Log
from domain.launch.model import Launch
from scripts import sr003_fk_report as fk_report

F07 = pytest.mark.xfail(
    strict=True,
    reason="F-07: day_log.trainee holds an operator service number but has no foreign key",
)


def reference_params():
    for (table, column), target in fk_report.REFERENCES.items():
        marks = [F07] if (table, column) == ("day_log", "trainee") else []
        yield pytest.param(table, column, target, id=f"{table}.{column}", marks=marks)


@pytest.mark.parametrize(("table", "column", "target"), list(reference_params()))
def test_sr003_reference_is_fk_in_models(table, column, target):
    assert (table, column, *target) in fk_report.model_fks()


@pytest.fixture(scope="module")
def migration_fks():
    return fk_report.migration_fks()


@pytest.mark.parametrize(("table", "column", "target"), list(reference_params()))
def test_sr003_reference_is_fk_in_migrations(table, column, target, migration_fks):
    assert (table, column, *target) in migration_fks


def test_sr003_migration_parser_reads_added_foreign_keys():
    # A later migration adding the missing trainee FK (F-07) would use ALTER TABLE.
    ddl = (
        "CREATE TABLE day_log (\n    id INTEGER NOT NULL, \n"
        "    FOREIGN KEY(winch_id) REFERENCES winches (id)\n);\n"
        "ALTER TABLE day_log ADD CONSTRAINT fk_day_log_trainee "
        "FOREIGN KEY(trainee) REFERENCES operators (service_no);\n"
    )
    assert fk_report.parse_fks(ddl) == {
        ("day_log", "winch_id", "winches", "id"),
        ("day_log", "trainee", "operators", "service_no"),
    }


def test_sr003_railway_url_gets_a_driver():
    assert fk_report.normalise_url("mysql://u:p@host:3306/railway") == "mysql+mysqlconnector://u:p@host:3306/railway"
    assert fk_report.normalise_url("sqlite:///x.db") == "sqlite:///x.db"


def test_sr003_report_lists_every_source_side_by_side(tmp_path, capsys):
    live_db = tmp_path / "live.db"
    engine = create_engine(f"sqlite:///{live_db}")
    Base.metadata.create_all(engine)
    engine.dispose()
    out = tmp_path / "fk-report.md"

    status = fk_report.main(["--url", f"sqlite:///{live_db}", "--out", str(out)])

    report = out.read_text()
    assert report == capsys.readouterr().out
    assert status == 1  # trainee has no FK anywhere (F-07)
    assert "| `day_log.trainee` | `operators.service_no` | **missing** | **missing** | **missing** |" in report
    for (table, column), (ref_table, ref_column) in fk_report.REFERENCES.items():
        if (table, column) != ("day_log", "trainee"):
            assert f"| `{table}.{column}` | `{ref_table}.{ref_column}` | FK | FK | FK |" in report


def test_sr003_report_refuses_an_empty_live_url(capsys):
    # --url "$MYSQL_PUBLIC_URL" with the variable unset must not pass as a run.
    with pytest.raises(SystemExit) as exit_info:
        fk_report.main(["--url", ""])
    assert exit_info.value.code == 2
    assert "--url is empty" in capsys.readouterr().err


# What `railway ssh ... mysql -B -e LIVE_FK_QUERY` writes: a header row, then one
# tab-separated row per FK. The warning line stands for any non-data noise.
LIVE_TSV = (
    "mysql: [Warning] Using a password on the command line interface can be insecure.\n"
    "TABLE_NAME\tCOLUMN_NAME\tREFERENCED_TABLE_NAME\tREFERENCED_COLUMN_NAME\n"
    "day_log\toperator_sn\toperators\tservice_no\n"
    "day_log\tsquadron_id\tsquadrons\tid\n"
    "day_log\twinch_id\twinches\tid\n"
    "launches\toperator_sn\toperators\tservice_no\n"
    "launches\tsquadron_id\tsquadrons\tid\n"
    "launches\twinch_id\twinches\tid\n"
    "operators\tsquadron_id\tsquadrons\tid\n"
    "winches\tsquadron_id\tsquadrons\tid\n"
)


def test_sr003_live_tsv_parser_skips_header_and_noise():
    fks = fk_report.parse_live_tsv(LIVE_TSV)
    assert len(fks) == 8
    assert ("day_log", "winch_id", "winches", "id") in fks
    assert not any(fk[0] == "TABLE_NAME" for fk in fks)


def test_sr003_report_from_live_tsv(tmp_path, capsys):
    live_tsv = tmp_path / "live-fks.tsv"
    live_tsv.write_text(LIVE_TSV)

    status = fk_report.main(["--live-tsv", str(live_tsv)])

    report = capsys.readouterr().out
    assert status == 1  # trainee (F-07)
    assert "Live column source: `live-fks.tsv` (LIVE_FK_QUERY output)." in report
    assert "| `day_log.trainee` | `operators.service_no` | **missing** | **missing** | **missing** |" in report
    assert "| `launches.operator_sn` | `operators.service_no` | FK | FK | FK |" in report


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--live-tsv", "EMPTY"], id="tsv-without-foreign-keys"),
        pytest.param(["--live-tsv", "MISSING"], id="tsv-file-missing"),
        pytest.param(["--live-tsv", "EMPTY", "--url", "sqlite:///x.db"], id="both-live-sources"),
    ],
)
def test_sr003_report_refuses_a_bad_live_source(args, tmp_path, capsys):
    # The ssh step failing must not produce a report that looks like a live run.
    empty = tmp_path / "empty.tsv"
    empty.write_text("Error: could not connect\n")
    paths = {"EMPTY": str(empty), "MISSING": str(tmp_path / "missing.tsv")}
    with pytest.raises(SystemExit) as exit_info:
        fk_report.main([paths.get(arg, arg) for arg in args])
    assert exit_info.value.code == 2


def test_sr003_report_without_live_url_checks_models_and_migrations_only(capsys, monkeypatch):
    monkeypatch.delenv("SR003_DATABASE_URL", raising=False)
    fk_report.main([])
    assert "| `launches.winch_id` | `winches.id` | FK | FK | not checked |" in capsys.readouterr().out


# Orphan inserts: the test database enforces FKs (conftest pragma), as MySQL does.

@pytest_asyncio.fixture
async def parents(seed, db_session):
    await seed.squadron("A VGS")
    await seed.winch(1, "A VGS")
    await seed.operator("OP-A", "A VGS")
    await db_session.commit()


VALID_REFS = {"squadron_id": "A VGS", "winch_id": 1, "operator_sn": "OP-A"}
ORPHAN_REFS = {"squadron_id": "NO SUCH VGS", "winch_id": 999, "operator_sn": "NO-SUCH-OP"}


def make_row(table: str, refs: dict):
    now = datetime.now(timezone.utc)
    if table == "day_log":
        return Day_Log(type="sign_on", timestamp=now, **refs)
    return Launch(drum="left", launch_number=1, timestamp=now, **refs)


@pytest.mark.asyncio
@pytest.mark.parametrize("table", ["day_log", "launches"])
async def test_sr003_valid_references_insert(table, parents, db_session):
    db_session.add(make_row(table, VALID_REFS))
    await db_session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("table", ["day_log", "launches"])
@pytest.mark.parametrize("column", ["squadron_id", "winch_id", "operator_sn"])
async def test_sr003_orphan_reference_is_rejected(table, column, parents, db_session):
    db_session.add(make_row(table, {**VALID_REFS, column: ORPHAN_REFS[column]}))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()
