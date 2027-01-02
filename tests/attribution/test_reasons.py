from uuid import uuid4

import pytest
from psycopg import sql

from onto_query.attribution.closure import close_attribution
from onto_query.attribution.reasons import attribute_gap, attribute_loss
from onto_query.attribution.types import Comparison
from tests.spatial.postgis_helper import connect_postgis


class _RedactedConnection:
    def __init__(self, connection) -> None:
        self._connection = connection

    def __getattr__(self, name: str):
        return getattr(self._connection, name)

    def execute(self, *args, **kwargs):
        try:
            return self._connection.execute(*args, **kwargs)
        except Exception as exc:
            raise RuntimeError(
                f"PostGIS operation failed ({type(exc).__name__})"
            ) from None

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
        conn.commit()
        yield _RedactedConnection(conn)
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


def ewkt(wkt: str) -> str:
    return f"SRID=4490;{wkt}"


def loss_comparison(loss_wkt: str) -> Comparison:
    return Comparison(
        form="stock_loss",
        raw_delta_km2=-1,
        aligned_delta_km2=-1,
        caliber_delta_km2=0,
        loss_geom=ewkt(loss_wkt),
    )


def test_loss_reasons_follow_fixed_priority_without_area_overlap(postgis_schema) -> None:
    conn = postgis_schema
    loss = "POLYGON((120 30,120.003 30,120.003 30.001,120 30.001,120 30))"
    zone_removed = (
        "POLYGON((120 30,120.002 30,120.002 30.001,120 30.001,120 30))"
    )
    quality_tightened = (
        "POLYGON((120.001 30,120.003 30,120.003 30.001,"
        "120.001 30.001,120.001 30))"
    )

    result = attribute_loss(
        loss_comparison(loss),
        [
            {
                "reason": "quality_tightened",
                "geom": ewkt(quality_tightened),
                "evidence_id": "evidence-quality",
            },
            {
                "reason": "zone_removed",
                "geom": ewkt(zone_removed),
                "evidence_id": "evidence-zone",
            },
        ],
        conn=conn,
    )

    assert [bucket.reason for bucket in result.buckets] == [
        "zone_removed",
        "quality_tightened",
    ]
    assert result.evidence_ids == ["evidence-quality", "evidence-zone"]
    assert result.buckets[0].evidence_ids == ["evidence-zone"]
    assert result.buckets[1].evidence_ids == ["evidence-quality"]

    expected_quality = (
        "POLYGON((120.002 30,120.003 30,120.003 30.001,"
        "120.002 30.001,120.002 30))"
    )
    zone_equals, quality_equals, overlap_m2 = conn.execute(
        """
        SELECT
            ST_Equals(%s::geometry, ST_GeomFromEWKT(%s)),
            ST_Equals(%s::geometry, ST_GeomFromEWKT(%s)),
            ST_Area(ST_Intersection(%s::geometry, %s::geometry)::geography)
        """,
        (
            result.buckets[0].geom,
            ewkt(zone_removed),
            result.buckets[1].geom,
            ewkt(expected_quality),
            result.buckets[0].geom,
            result.buckets[1].geom,
        ),
    ).fetchone()
    assert zone_equals is True
    assert quality_equals is True
    assert overlap_m2 == pytest.approx(0, abs=1e-6)


def test_sub_10m2_components_are_slivers_not_reason_area(postgis_schema) -> None:
    conn = postgis_schema
    large = "POLYGON((120 30,120.001 30,120.001 30.001,120 30.001,120 30))"
    tiny = (
        "POLYGON((120.002 30,120.002005 30,120.002005 30.000005,"
        "120.002 30.000005,120.002 30))"
    )
    loss = (
        "MULTIPOLYGON(((120 30,120.001 30,120.001 30.001,120 30.001,120 30)),"
        "((120.002 30,120.002005 30,120.002005 30.000005,"
        "120.002 30.000005,120.002 30)))"
    )

    result = attribute_loss(
        loss_comparison(loss),
        [{"reason": "other", "geom": ewkt(loss), "evidence_id": "evidence-mixed"}],
        conn=conn,
    )

    large_area_km2, tiny_area_km2, tiny_area_m2, overlap_m2 = conn.execute(
        """
        SELECT
            ST_Area(ST_GeomFromEWKT(%s)::geography) / 1e6,
            ST_Area(ST_GeomFromEWKT(%s)::geography) / 1e6,
            ST_Area(ST_GeomFromEWKT(%s)::geography),
            ST_Area(ST_Intersection(%s::geometry, ST_GeomFromEWKT(%s))::geography)
        """,
        (ewkt(large), ewkt(tiny), ewkt(tiny), result.buckets[0].geom, ewkt(tiny)),
    ).fetchone()
    assert 0 < tiny_area_m2 < 10
    assert result.sliver_area_km2 == pytest.approx(tiny_area_km2, abs=1e-12)
    assert result.buckets[0].area_km2 == pytest.approx(large_area_km2, abs=1e-9)
    assert overlap_m2 == pytest.approx(0, abs=1e-6)
    assert result.residual_km2 == pytest.approx(0, abs=1e-9)
    assert result.closed is True


def test_residual_above_two_percent_is_reported_and_not_closed(postgis_schema) -> None:
    conn = postgis_schema
    loss = "POLYGON((120 30,120.001 30,120.001 30.001,120 30.001,120 30))"
    explained = (
        "POLYGON((120 30,120.0008 30,120.0008 30.001,120 30.001,120 30))"
    )

    result = attribute_loss(
        loss_comparison(loss),
        [
            {
                "reason": "ledger_correction",
                "geom": ewkt(explained),
                "evidence_id": "evidence-ledger",
            }
        ],
        conn=conn,
    )

    loss_area_km2, expected_residual_km2, exceeds_threshold = conn.execute(
        """
        WITH inputs AS (
            SELECT ST_GeomFromEWKT(%s) AS loss, ST_GeomFromEWKT(%s) AS explained
        ), areas AS (
            SELECT
                ST_Area(loss::geography) / 1e6 AS loss_area,
                ST_Area(ST_Difference(loss, explained)::geography) / 1e6 AS residual
            FROM inputs
        )
        SELECT loss_area, residual, residual > loss_area * 0.02
        FROM areas
        """,
        (ewkt(loss), ewkt(explained)),
    ).fetchone()
    assert exceeds_threshold is True
    assert expected_residual_km2 > 0
    assert result.residual_km2 == pytest.approx(expected_residual_km2, abs=1e-12)
    assert result.residual_km2 > 0
    assert result.closed is False
    assert result.sliver_area_km2 == pytest.approx(0, abs=1e-12)
    assert result.buckets[0].area_km2 + result.residual_km2 == pytest.approx(
        loss_area_km2, abs=1e-9
    )
    assert result.evidence_ids == ["evidence-ledger"]


def test_gap_statuses_are_fixed_priority_and_mutually_exclusive(postgis_schema) -> None:
    conn = postgis_schema
    gap = "POLYGON((120 30,120.003 30,120.003 30.001,120 30.001,120 30))"
    unplanned = "POLYGON((120 30,120.002 30,120.002 30.001,120 30.001,120 30))"
    outside_window = (
        "POLYGON((120.001 30,120.003 30,120.003 30.001,"
        "120.001 30.001,120.001 30))"
    )
    comparison = Comparison(
        form="progress_gap",
        raw_delta_km2=1,
        aligned_delta_km2=1,
        caliber_delta_km2=0,
        gap_geom=ewkt(gap),
    )

    result = attribute_gap(
        comparison,
        [
            {
                "status": "outside_window",
                "geom": ewkt(outside_window),
                "evidence_id": "evidence-outside",
            },
            {
                "status": "unplanned",
                "geom": ewkt(unplanned),
                "evidence_id": "evidence-unplanned",
            },
        ],
        conn=conn,
    )

    assert [bucket.status for bucket in result.buckets] == [
        "unplanned",
        "outside_window",
    ]
    expected_outside = (
        "POLYGON((120.002 30,120.003 30,120.003 30.001,"
        "120.002 30.001,120.002 30))"
    )
    outside_equals, overlap_m2 = conn.execute(
        """
        SELECT
            ST_Equals(%s::geometry, ST_GeomFromEWKT(%s)),
            ST_Area(ST_Intersection(%s::geometry, %s::geometry)::geography)
        """,
        (
            result.buckets[1].geom,
            ewkt(expected_outside),
            result.buckets[0].geom,
            result.buckets[1].geom,
        ),
    ).fetchone()
    assert outside_equals is True
    assert overlap_m2 == pytest.approx(0, abs=1e-6)
    assert result.residual_km2 == pytest.approx(0, abs=1e-9)
    assert result.closed is True
    assert result.evidence_ids == ["evidence-outside", "evidence-unplanned"]


def test_plain_wkt_cause_rows_use_epsg4490(postgis_schema) -> None:
    conn = postgis_schema
    loss = "POLYGON((120 30,120.001 30,120.001 30.001,120 30.001,120 30))"

    result = attribute_loss(
        loss_comparison(loss),
        [{"reason": "zone_removed", "geom": loss, "evidence_id": "evidence-wkt"}],
        conn=conn,
    )

    srid = conn.execute(
        "SELECT ST_SRID(%s::geometry)", (result.buckets[0].geom,)
    ).fetchone()[0]
    assert srid == 4490
    assert result.residual_km2 == pytest.approx(0, abs=1e-9)
    assert result.closed is True


@pytest.mark.parametrize(
    ("bucket_areas", "expected_residual", "expected_closed"),
    [
        ([1e-13], -1e-13, False),
        ([], 0.0, True),
    ],
    ids=["nonzero-residual", "zero-residual"],
)
def test_zero_target_closes_only_for_exact_zero_residual(
    postgis_schema,
    bucket_areas: list[float],
    expected_residual: float,
    expected_closed: bool,
) -> None:
    _, residual_km2, closed = close_attribution(
        postgis_schema,
        ewkt("GEOMETRYCOLLECTION EMPTY"),
        bucket_areas,
        [],
    )

    assert residual_km2 == pytest.approx(expected_residual, abs=1e-15)
    assert closed is expected_closed
