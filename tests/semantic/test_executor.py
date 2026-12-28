from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import sql
from pydantic import ValidationError

import onto_query.semantic.executor as semantic_executor
from onto_query.attribution.compare import DELTAS_SQL, LOSS_GEOM_SQL
from onto_query.ontology.types import AreaMetricSpec
from onto_query.semantic.executor import execute_metric_query
from onto_query.semantic.query import MetricResult, QueryContext, SemanticQuery
from onto_query.semantic.registry import (
    ClarifyRequired,
    DEFAULT_REGISTRY,
    UnknownTerm,
    resolve_meaning,
)
from onto_query.spatial.coverage import (
    COVERAGE_SQL,
    CoverageSnapshot,
)
from onto_query.spatial.resources import schema_sql
from tests.spatial.postgis_helper import connect_postgis


ROOT = Path(__file__).resolve().parents[2]
STAGE = "亚米主时相"
AS_OF = date(2026, 6, 30)
PREVIOUS_AS_OF = date(2026, 5, 31)


def area_spec() -> AreaMetricSpec:
    return AreaMetricSpec(
        version="coverage-v1",
        geometry_version="geometry-v1",
        cloud_max=20,
        off_nadir_max=30,
        time_window={"start": "2026-01-01", "end": "2026-12-31"},
        required_quality={"good"},
        product_levels={"L2"},
        area_method="geography",
        grid_size_m=0,
        sliver_threshold_m2=10,
        rounding=6,
    )


class ConnectionMustNotBeUsed:
    def execute(self, *args, **kwargs):
        raise AssertionError("connection used before semantic execution was approved")


class RedactedConnection:
    def __init__(self, connection) -> None:
        self._connection = connection

    def __getattr__(self, name: str):
        return getattr(self._connection, name)

    def __repr__(self) -> str:
        return "<PostGIS test connection; values redacted>"


@pytest.fixture
def postgis_schema():
    conn = connect_postgis()
    schema_name = f"onto_query_test_{uuid4().hex}"
    identifier = sql.Identifier(schema_name)
    try:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        conn.execute(sql.SQL("SET search_path TO {}, public").format(identifier))
        conn.execute(schema_sql())
        conn.execute(
            (ROOT / "tests/fixtures/postgis/seed.sql").read_text(encoding="utf-8")
        )
        conn.commit()
        yield RedactedConnection(conn)
    finally:
        conn.rollback()
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(identifier))
        conn.commit()
        schema_remains = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)",
            (schema_name,),
        ).fetchone()[0]
        conn.close()
        assert not schema_remains, "disposable PostGIS schema was not dropped"


class SingleRowConnection:
    def __init__(self, row) -> None:
        self.row = row
        self.calls = []

    def execute(self, statement, parameters):
        self.calls.append((statement, parameters))
        if statement != COVERAGE_SQL:
            raise AssertionError("semantic executor dispatched an unapproved statement")
        return self

    def fetchone(self):
        return self.row


class ComparisonConnection:
    def __init__(self) -> None:
        self.calls = []

    def execute(self, statement, parameters):
        self.calls.append((statement, parameters))
        if statement == COVERAGE_SQL:
            as_of = parameters["as_of"]
            area = 2.5 if as_of == PREVIOUS_AS_OF else 1.25
            row = (
                parameters["snapshot_id"],
                parameters["geometry_version"],
                area,
                area,
                area,
                area,
                "SRID=4490;POLYGON((120 30,120 31,121 31,120 30))",
                as_of,
            )
        elif statement == DELTAS_SQL:
            assert parameters == {
                "previous_area": 2.5,
                "current_area": 1.25,
                "aligned_previous_area": 2.5,
            }
            row = (-1.25, -1.25, 0.0)
        elif statement == LOSS_GEOM_SQL:
            row = ("SRID=4490;POLYGON((120 30,120 31,121 31,120 30))",)
        else:
            raise AssertionError("semantic executor dispatched an unapproved statement")
        return SingleRowConnection(row)


def selected_comparison_query() -> SemanticQuery:
    return SemanticQuery(
        term="覆盖变化",
        stage=STAGE,
        as_of=AS_OF,
        previous_as_of=PREVIOUS_AS_OF,
        selected_meaning_iri="urn:onto-query:coverage-comparison",
    )


def selected_coverage_query() -> SemanticQuery:
    return SemanticQuery(
        term="有效覆盖",
        stage=STAGE,
        as_of=AS_OF,
        selected_meaning_iri="urn:onto-query:effective-coverage",
    )


def test_same_stage_month_requires_clarification_with_full_candidates() -> None:
    result = resolve_meaning("月", STAGE)

    assert isinstance(result, ClarifyRequired)
    assert [
        (candidate.iri, candidate.definition, candidate.stage)
        for candidate in result.candidates
    ] == [
        (
            "urn:onto-query:task-phase-month",
            "任务时相所在的自然月",
            STAGE,
        ),
        (
            "urn:onto-query:acquisition-month",
            "卫星影像实际拍摄日期所在的自然月",
            STAGE,
        ),
    ]


def test_unknown_term_is_distinct_from_clarification() -> None:
    result = resolve_meaning("未收录词", STAGE)

    assert isinstance(result, UnknownTerm)
    assert result.term == "未收录词"
    assert result.stage == STAGE


def test_ambiguous_meaning_cannot_execute_without_explicit_selection() -> None:
    query = SemanticQuery(term="月", stage=STAGE, as_of=AS_OF)
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(), spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    with pytest.raises(ValueError, match="explicit disambiguation"):
        execute_metric_query(query, context)


@pytest.mark.parametrize(
    "query",
    [
        SemanticQuery(term="有效覆盖", stage=STAGE, as_of=AS_OF),
        SemanticQuery(
            term="覆盖变化",
            stage=STAGE,
            as_of=AS_OF,
            previous_as_of=PREVIOUS_AS_OF,
        ),
    ],
    ids=["unique-coverage", "unique-comparison"],
)
def test_unique_executable_meaning_requires_explicit_selection(query) -> None:
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(), spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    with pytest.raises(ValueError, match="explicit disambiguation"):
        execute_metric_query(query, context)


def test_explicitly_selected_meaning_without_binding_cannot_execute() -> None:
    query = SemanticQuery(
        term="月",
        stage=STAGE,
        as_of=AS_OF,
        selected_meaning_iri="urn:onto-query:task-phase-month",
    )
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(), spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    with pytest.raises(ValueError, match="no approved metric binding"):
        execute_metric_query(query, context)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("function_name", "materialize_coverage"),
        ("table_name", "scene"),
        ("raw_sql", "SELECT 1"),
        ("permission_scope", "all"),
        ("binding", "materialize_coverage"),
        ("handler", len),
    ],
)
def test_query_rejects_executable_and_permission_fields(field, value) -> None:
    with pytest.raises(ValidationError):
        SemanticQuery(
            term="月",
            stage=STAGE,
            as_of=AS_OF,
            **{field: value},
        )


def test_explicitly_selected_unique_coverage_executes_registered_binding() -> None:
    row = (
        "coverage:" + "0" * 64,
        "geometry-v1",
        1.25,
        1.25,
        1.25,
        1.25,
        "SRID=4490;POLYGON((120 30,120 31,121 31,120 30))",
        AS_OF,
    )
    conn = SingleRowConnection(row)
    context = QueryContext(conn=conn, spec=area_spec(), registry=DEFAULT_REGISTRY)

    result = execute_metric_query(selected_coverage_query(), context)

    assert isinstance(result, MetricResult)
    assert result.meaning_iri == "urn:onto-query:effective-coverage"
    assert result.snapshot == CoverageSnapshot(*row)
    assert result.previous_snapshot is None
    assert result.comparison is None
    assert len(conn.calls) == 1
    statement, parameters = conn.calls[0]
    assert statement == COVERAGE_SQL
    assert parameters["geometry_version"] == "geometry-v1"
    assert parameters["as_of"] == AS_OF


def test_approved_iri_from_another_candidate_set_is_rejected() -> None:
    query = SemanticQuery(
        term="月",
        stage=STAGE,
        as_of=AS_OF,
        selected_meaning_iri="urn:onto-query:effective-coverage",
    )
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(), spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    with pytest.raises(ValueError, match="not a clarification candidate"):
        execute_metric_query(query, context)


def test_albers_fails_before_semantic_binding_uses_connection() -> None:
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(),
        spec=area_spec().model_copy(update={"area_method": "albers"}),
        registry=DEFAULT_REGISTRY,
    )

    with pytest.raises(NotImplementedError, match="projection/SRID"):
        execute_metric_query(selected_coverage_query(), context)


def test_explicitly_selected_unique_comparison_executes_postgis_comparison() -> None:
    conn = ComparisonConnection()
    context = QueryContext(conn=conn, spec=area_spec(), registry=DEFAULT_REGISTRY)

    result = execute_metric_query(selected_comparison_query(), context)

    assert result.meaning_iri == "urn:onto-query:coverage-comparison"
    assert result.previous_snapshot is not None
    assert result.previous_snapshot.as_of == PREVIOUS_AS_OF
    assert result.previous_snapshot.total_area_km2 == 2.5
    assert result.snapshot.as_of == AS_OF
    assert result.snapshot.total_area_km2 == 1.25
    assert result.comparison is not None
    assert result.comparison.form == "stock_loss"
    assert result.comparison.raw_delta_km2 == -1.25
    assert result.comparison.aligned_delta_km2 == -1.25
    assert result.comparison.caliber_delta_km2 == 0.0
    assert result.comparison.loss_geom == (
        "SRID=4490;POLYGON((120 30,120 31,121 31,120 30))"
    )
    assert [statement for statement, _ in conn.calls] == [
        COVERAGE_SQL,
        COVERAGE_SQL,
        DELTAS_SQL,
        LOSS_GEOM_SQL,
    ]


def test_comparison_requires_previous_as_of_before_connection_use() -> None:
    query = selected_comparison_query().model_copy(update={"previous_as_of": None})
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(), spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    with pytest.raises(ValueError, match="previous_as_of"):
        execute_metric_query(query, context)


def test_comparison_rejects_previous_date_after_current_date_before_io() -> None:
    with pytest.raises(ValidationError, match="previous_as_of"):
        SemanticQuery(
            term="覆盖变化",
            stage=STAGE,
            as_of=PREVIOUS_AS_OF,
            previous_as_of=AS_OF,
            selected_meaning_iri="urn:onto-query:coverage-comparison",
        )


def _connection_used(*args, **kwargs):
    raise RuntimeError("CONNECTION_USED")


def test_current_nonzero_grid_is_rejected_before_any_materialization(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        semantic_executor, "materialize_coverage", _connection_used
    )
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(),
        spec=area_spec().model_copy(update={"grid_size_m": 0.01}),
        previous_spec=area_spec(),
        registry=DEFAULT_REGISTRY,
    )

    with pytest.raises(ValueError, match="grid_size_m"):
        execute_metric_query(selected_comparison_query(), context)


def test_previous_nonzero_grid_is_rejected_before_any_materialization(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        semantic_executor, "materialize_coverage", _connection_used
    )
    context = QueryContext(
        conn=ConnectionMustNotBeUsed(),
        spec=area_spec(),
        previous_spec=area_spec().model_copy(update={"grid_size_m": 0.01}),
        registry=DEFAULT_REGISTRY,
    )

    with pytest.raises(ValueError, match="grid_size_m"):
        execute_metric_query(selected_comparison_query(), context)


def test_clarified_coverage_executes_against_disposable_postgis(postgis_schema) -> None:
    context = QueryContext(
        conn=postgis_schema, spec=area_spec(), registry=DEFAULT_REGISTRY
    )

    result = execute_metric_query(selected_coverage_query(), context)

    assert result.meaning_iri == "urn:onto-query:effective-coverage"
    assert result.snapshot.total_area_km2 == pytest.approx(1.068, abs=0.01)
    assert result.snapshot.geometry_version == "geometry-v1"
    assert result.snapshot.as_of == AS_OF
    assert result.previous_snapshot is None
    assert result.comparison is None
