import pytest
from sqlglot import exp, parse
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


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_create_physical_replication_slot('review_slot') LIMIT 1",
        "SELECT pg_catalog.pg_create_physical_replication_slot('review_slot') LIMIT 1",
        "SELECT pg_create_logical_replication_slot('review_slot', 'pgoutput') LIMIT 1",
        "SELECT pg_replication_origin_create('review_origin') LIMIT 1",
        "SELECT pg_backup_start('review_backup') LIMIT 1",
        "SELECT custom_side_effect() LIMIT 1",
        "SELECT review_utils.side_effect() LIMIT 1",
        "SELECT public.st_area('invalid'::geometry) LIMIT 1",
    ],
)
def test_rejects_functions_outside_explicit_read_only_allowlist(sql: str) -> None:
    with pytest.raises(ValueError):
        assert_read_only_select(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT ST_AsEWKT(ST_GeomFromText('POINT(120 30)', 4490)) LIMIT 1",
        "SELECT ST_Area(ST_GeomFromText('POINT(120 30)', 4490)::geography) LIMIT 1",
        "SELECT COUNT(*) OVER() FROM coverage_snapshot LIMIT 1",
        "SELECT abs(-1), round(1.234, 2) LIMIT 1",
    ],
)
def test_allows_explicit_math_and_postgis_read_only_functions(sql: str) -> None:
    statement = assert_read_only_select(sql)

    assert isinstance(statement, Select)


@pytest.mark.parametrize(
    ("sql", "operator_path"),
    [
        ("SELECT 1 OPERATOR(public.+) 2 LIMIT 1", "public.+"),
        (
            "SELECT 1 OPERATOR(public.illegitimate) 2 LIMIT 1",
            "public.illegitimate",
        ),
        ("SELECT 1 OPERATOR(pg_catalog.+) 2 LIMIT 1", "pg_catalog.+"),
    ],
)
def test_rejects_postgres_operator_function_paths_after_ast_parse(
    sql: str, operator_path: str
) -> None:
    parsed = parse(sql, read="postgres")
    operator_nodes = [
        node for node in parsed[0].walk() if isinstance(node, exp.Operator)
    ]
    assert len(operator_nodes) == 1
    assert operator_nodes[0].args["operator"] == operator_path

    with pytest.raises(ValueError, match="OPERATOR"):
        assert_read_only_select(sql)


def test_allows_plain_arithmetic_operators() -> None:
    statement = assert_read_only_select("SELECT -1 + 2 * 3 - 4 / 2 LIMIT 1")

    assert isinstance(statement, Select)
