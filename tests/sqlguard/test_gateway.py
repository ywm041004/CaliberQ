import pytest
from sqlglot.expressions import Select

from onto_query.sqlguard.gateway import assert_read_only_select


def test_select_with_limit_returns_select() -> None:
    statement = assert_read_only_select("SELECT 1 LIMIT 1")

    assert isinstance(statement, Select)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE coverage",
        "SELECT 1 INTO copied_coverage LIMIT 1",
        "SELECT 1 LIMIT 1; SELECT 2 LIMIT 1",
        "SELECT 1",
    ],
)
def test_rejects_non_read_only_or_unbounded_statements(sql: str) -> None:
    with pytest.raises(ValueError):
        assert_read_only_select(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1 LIMIT 1001",
        "SELECT 1 LIMIT ALL",
        "SELECT 1 LIMIT 1.5",
        "SELECT 1 LIMIT -1",
        "SELECT 1 LIMIT (SELECT 1)",
    ],
)
def test_rejects_missing_or_invalid_limit_bounds(sql: str) -> None:
    with pytest.raises(ValueError):
        assert_read_only_select(sql)


def test_enforces_caller_provided_max_limit() -> None:
    with pytest.raises(ValueError):
        assert_read_only_select("SELECT 1 LIMIT 2", max_limit=1)


@pytest.mark.parametrize("max_limit", [-1, 0, 1.5, True, 1001, 10**12])
def test_rejects_invalid_or_oversized_max_limit(max_limit) -> None:
    with pytest.raises(ValueError):
        assert_read_only_select("SELECT 1 LIMIT 1", max_limit=max_limit)


def test_allows_lower_caller_max_limit() -> None:
    statement = assert_read_only_select("SELECT 1 LIMIT 1", max_limit=1)

    assert isinstance(statement, Select)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT nextval('coverage_seq') LIMIT 1",
        "SELECT pg_sleep(1) LIMIT 1",
        "SELECT pg_catalog.pg_sleep(1) LIMIT 1",
        "SELECT pg_read_file('/etc/passwd') LIMIT 1",
        "SELECT lo_import('/tmp/coverage') LIMIT 1",
        "WITH changed AS (DELETE FROM coverage RETURNING *) "
        "SELECT * FROM changed LIMIT 1",
        "WITH changed AS (UPDATE coverage SET value = 0 RETURNING *) "
        "SELECT * FROM changed LIMIT 1",
        "SELECT * FROM coverage FOR UPDATE LIMIT 1",
    ],
)
def test_rejects_dangerous_functions_nested_dml_and_locking(sql: str) -> None:
    with pytest.raises(ValueError):
        assert_read_only_select(sql)


def test_rejects_nested_select_into() -> None:
    sql = "SELECT * FROM (SELECT 1 INTO nested_target) AS nested LIMIT 1"

    with pytest.raises(ValueError):
        assert_read_only_select(sql)
