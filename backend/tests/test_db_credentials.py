import pytest

from database.credentials import resolve_db_password


@pytest.mark.parametrize("missing", [None, ""])
def test_production_without_password_fails_fast(missing):
    with pytest.raises(RuntimeError, match="must be set when ENVIRONMENT=production"):
        resolve_db_password("production", missing)


def test_production_with_password_uses_it():
    assert resolve_db_password("production", "s3cret") == "s3cret"


def test_non_production_allows_missing_password():
    assert resolve_db_password("local", None) is None
