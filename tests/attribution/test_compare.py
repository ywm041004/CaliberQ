from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import sql

from onto_query.attribution.compare import compare_snapshots
from onto_query.ontology.types import AreaMetricSpec
from onto_query.spatial.coverage import CoverageSnapshot, materialize_coverage
from tests.spatial.postgis_helper import connect_postgis


ROOT = Path(__file__).resolve().parents[2]
PREVIOUS_AS_OF = date(2026, 6, 30)
CURRENT_AS_OF = date(2026, 7, 31)
OUTER_SQUARE = (
    "POLYGON((120 30,120.02 30,120.02 30.02,120 30.02,120 30))"
)
INNER_SQUARE = (
    "POLYGON((120.005 30.005,120.015 30.005,120.015 30.015,"
    "120.005 30.015,120.005 30.005))"
)


class _RedactedConnection:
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
        conn.execute(
            (ROOT / "src/onto_query/spatial/schema.sql").read_text(encoding="utf-8")
        )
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
        grid_size_m=0.01,
        sliver_threshold_m2=10,
        rounding=6,
    )


def insert_zone(conn, geometry_version: str, geom: str = OUTER_SQUARE) -> None:
    conn.execute(
        """
        INSERT INTO stat_zone (zone_id, geometry_version, geom)
        VALUES (%s, %s, ST_GeomFromText(%s, 4490))
        """,
        (f"zone-{geometry_version}", geometry_version, geom),
    )


def insert_scene(
    conn,
    geometry_version: str,
    geom: str = OUTER_SQUARE,
    acquired_on: date = date(2026, 3, 1),
) -> None:
    conn.execute(
        """
        INSERT INTO scene (
            scene_id, scene_kind, acquired_on, cloud, off_nadir,
            quality_flags, product_level, geometry_version, geom
        )
        VALUES (
            %s, 'comm', %s, 10, 5, ARRAY['good'], 'L2', %s,
            ST_GeomFromText(%s, 4490)
        )
        """,
        (f"scene-{geometry_version}", acquired_on, geometry_version, geom),
    )


def replace_scene_geometry(conn, geometry_version: str, geom: str) -> None:
    conn.execute(
        """
        UPDATE scene
        SET geom = ST_GeomFromText(%s, 4490)
        WHERE geometry_version = %s
        """,
        (geom, geometry_version),
    )


def assert_geometry_equals(conn, actual: str, expected: str) -> None:
    equals, srid = conn.execute(
        """
        SELECT ST_Equals(%s::geometry, ST_GeomFromText(%s, 4490)),
               ST_SRID(%s::geometry)
        """,
        (actual, expected, actual),
    ).fetchone()
    assert equals is True
    assert srid == 4490


def assert_geometry_empty(conn, actual: str) -> None:
    is_empty = conn.execute(
        "SELECT ST_IsEmpty(%s::geometry)", (actual,)
    ).fetchone()[0]
    assert is_empty is True


@pytest.mark.parametrize(
    "spec_update",
    [
        {"geometry_version": "geometry-v2"},
        {"version": "coverage-v2"},
        {"cloud_max": 5},
    ],
    ids=["geometry-version", "spec-version", "same-version-different-content"],
)
def test_caliber_change_takes_precedence_over_area_decline(
    postgis_schema, spec_update: dict
) -> None:
    conn = postgis_schema
    insert_zone(conn, "geometry-v1")
    insert_scene(conn, "geometry-v1")
    insert_zone(conn, "geometry-v2")
    insert_scene(conn, "geometry-v2")
    previous = materialize_coverage(conn, area_spec(), PREVIOUS_AS_OF)

    current_spec = area_spec().model_copy(update=spec_update)
    replace_scene_geometry(conn, current_spec.geometry_version, INNER_SQUARE)
    current = materialize_coverage(conn, current_spec, CURRENT_AS_OF)
    assert current.total_area_km2 < previous.total_area_km2

    result = compare_snapshots(previous, current, current_spec, conn=conn)

    assert result.form == "caliber_change"
    assert result.raw_delta_km2 < 0
    assert result.aligned_delta_km2 == pytest.approx(0, abs=1e-9)
    assert result.caliber_delta_km2 == pytest.approx(result.raw_delta_km2, abs=1e-9)
    assert result.loss_geom is None
    assert result.gain_geom is None
    assert result.gap_geom is None


def test_same_caliber_area_decline_returns_stock_loss_geometry(postgis_schema) -> None:
    conn = postgis_schema
    insert_zone(conn, "geometry-v1")
    insert_scene(conn, "geometry-v1")
    spec = area_spec()
    previous = materialize_coverage(conn, spec, PREVIOUS_AS_OF)
    replace_scene_geometry(conn, "geometry-v1", INNER_SQUARE)
    current = materialize_coverage(conn, spec, CURRENT_AS_OF)

    result = compare_snapshots(previous, current, spec, conn=conn)

    assert result.form == "stock_loss"
    assert result.raw_delta_km2 < 0
    assert result.aligned_delta_km2 == pytest.approx(result.raw_delta_km2, abs=1e-9)
    assert result.caliber_delta_km2 == pytest.approx(0, abs=1e-9)
    expected_loss = (
        "POLYGON((120 30,120.02 30,120.02 30.02,120 30.02,120 30),"
        "(120.005 30.005,120.005 30.015,120.015 30.015,"
        "120.015 30.005,120.005 30.005))"
    )
    assert_geometry_equals(conn, result.loss_geom, expected_loss)
    assert result.gain_geom is None
    assert result.gap_geom is None


def test_stock_loss_with_empty_current_returns_all_previous_coverage(postgis_schema) -> None:
    conn = postgis_schema
    insert_zone(conn, "geometry-v1")
    insert_scene(conn, "geometry-v1")
    spec = area_spec()
    previous = materialize_coverage(conn, spec, PREVIOUS_AS_OF)
    conn.execute("DELETE FROM scene WHERE geometry_version = 'geometry-v1'")
    current = materialize_coverage(conn, spec, CURRENT_AS_OF)
    assert current.geom is None

    result = compare_snapshots(previous, current, spec, conn=conn)

    assert result.form == "stock_loss"
    assert_geometry_equals(conn, result.loss_geom, OUTER_SQUARE)


def test_same_caliber_non_decline_returns_gain_and_gap_geometries(postgis_schema) -> None:
    conn = postgis_schema
    zone_square = "POLYGON((120 30,120.03 30,120.03 30.03,120 30.03,120 30))"
    previous_square = (
        "POLYGON((120.01 30.01,120.02 30.01,120.02 30.02,"
        "120.01 30.02,120.01 30.01))"
    )
    current_square = (
        "POLYGON((120.005 30.005,120.025 30.005,120.025 30.025,"
        "120.005 30.025,120.005 30.005))"
    )
    insert_zone(conn, "geometry-v1", zone_square)
    insert_scene(conn, "geometry-v1", previous_square)
    spec = area_spec()
    previous = materialize_coverage(conn, spec, PREVIOUS_AS_OF)
    replace_scene_geometry(conn, "geometry-v1", current_square)
    current = materialize_coverage(conn, spec, CURRENT_AS_OF)

    result = compare_snapshots(previous, current, spec, conn=conn)

    assert result.form == "progress_gap"
    assert result.raw_delta_km2 > 0
    assert result.aligned_delta_km2 == pytest.approx(result.raw_delta_km2, abs=1e-9)
    assert result.caliber_delta_km2 == pytest.approx(0, abs=1e-9)
    assert result.loss_geom is None
    expected_gain = (
        "POLYGON((120.005 30.005,120.025 30.005,120.025 30.025,"
        "120.005 30.025,120.005 30.005),"
        "(120.01 30.01,120.01 30.02,120.02 30.02,120.02 30.01,120.01 30.01))"
    )
    expected_gap = (
        "POLYGON((120 30,120.03 30,120.03 30.03,120 30.03,120 30),"
        "(120.005 30.005,120.005 30.025,120.025 30.025,"
        "120.025 30.005,120.005 30.005))"
    )
    assert_geometry_equals(conn, result.gain_geom, expected_gain)
    assert_geometry_equals(conn, result.gap_geom, expected_gap)


@pytest.mark.parametrize("current_has_coverage", [False, True], ids=["empty", "gained"])
def test_progress_gap_treats_missing_coverage_as_empty_geometry(
    postgis_schema, current_has_coverage: bool
) -> None:
    conn = postgis_schema
    insert_zone(conn, "geometry-v1")
    spec = area_spec()
    previous = materialize_coverage(conn, spec, PREVIOUS_AS_OF)
    assert previous.geom is None
    if current_has_coverage:
        insert_scene(conn, "geometry-v1")
    current = materialize_coverage(conn, spec, CURRENT_AS_OF)

    result = compare_snapshots(previous, current, spec, conn=conn)

    assert result.form == "progress_gap"
    if current_has_coverage:
        assert_geometry_equals(conn, result.gain_geom, OUTER_SQUARE)
        assert_geometry_empty(conn, result.gap_geom)
    else:
        assert_geometry_equals(conn, result.gap_geom, OUTER_SQUARE)
        assert_geometry_empty(conn, result.gain_geom)


def test_albers_fails_fast_before_using_connection() -> None:
    class ConnectionMustNotBeUsed:
        def execute(self, *args, **kwargs):
            raise AssertionError("connection used before area_method validation")

    previous = CoverageSnapshot(
        "previous", "geometry-v1", 0, 0, 1, 0, None, PREVIOUS_AS_OF
    )
    current = CoverageSnapshot(
        "current", "geometry-v1", 0, 0, 1, 0, None, CURRENT_AS_OF
    )
    spec = area_spec().model_copy(update={"area_method": "albers"})

    with pytest.raises(NotImplementedError, match="projection/SRID"):
        compare_snapshots(
            previous, current, spec, conn=ConnectionMustNotBeUsed()
        )
