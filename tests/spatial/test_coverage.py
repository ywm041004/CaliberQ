from datetime import date
from decimal import Decimal
from pathlib import Path
import re
from uuid import uuid4

import pytest
from psycopg import sql
from psycopg.errors import UniqueViolation

from onto_query.ontology.identity import canonical_spec_fingerprint
from onto_query.ontology.types import AreaMetricSpec
from onto_query.spatial.coverage import COVERAGE_SQL, materialize_coverage
from onto_query.spatial.resources import schema_sql
from postgis_helper import connect_postgis


ROOT = Path(__file__).resolve().parents[2]
AS_OF = date(2026, 6, 30)
VALID_SQUARE = (
    "POLYGON((120 30,120.01 30,120.01 30.01,120 30.01,120 30))"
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
        conn.execute(schema_sql())
        conn.execute((ROOT / "tests/fixtures/postgis/seed.sql").read_text(encoding="utf-8"))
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
        grid_size_m=0,
        sliver_threshold_m2=10,
        rounding=6,
    )


def test_materializes_only_eligible_coverage_in_km2(postgis_schema) -> None:
    conn = postgis_schema

    snapshot = materialize_coverage(conn, area_spec(), AS_OF)

    assert snapshot.snapshot_id
    assert snapshot.geometry_version == "geometry-v1"
    assert snapshot.as_of == AS_OF
    assert snapshot.comm_area_km2 == pytest.approx(1.068, abs=0.01)
    assert snapshot.pub_area_km2 == pytest.approx(snapshot.comm_area_km2)
    assert snapshot.overlap_area_km2 == pytest.approx(snapshot.comm_area_km2)
    assert snapshot.total_area_km2 == pytest.approx(snapshot.comm_area_km2)
    assert snapshot.total_area_km2 < 2.0, "cloud=80 scene polluted the effective union"
    assert (
        snapshot.comm_area_km2
        + snapshot.pub_area_km2
        - snapshot.overlap_area_km2
        == pytest.approx(snapshot.total_area_km2, abs=1e-9)
    )

    geom_srid, equals_valid_square = conn.execute(
        """
        SELECT ST_SRID(%s::geometry),
               ST_Equals(%s::geometry, ST_GeomFromText(%s, 4490))
        """,
        (snapshot.geom, snapshot.geom, VALID_SQUARE),
    ).fetchone()
    assert geom_srid == 4490
    assert equals_valid_square

    metadata = conn.execute(
        """
        SELECT spec_version, geometry_version, as_of, grid_size_m, spec_fingerprint
        FROM coverage_snapshot
        WHERE snapshot_id = %s
        """,
        (snapshot.snapshot_id,),
    ).fetchone()
    assert metadata == (
        "coverage-v1",
        "geometry-v1",
        AS_OF,
        Decimal("0"),
        canonical_spec_fingerprint(area_spec()),
    )


def test_same_version_different_cloud_max_preserves_both_snapshots(postgis_schema) -> None:
    conn = postgis_schema
    original_spec = area_spec()
    stricter_spec = original_spec.model_copy(update={"cloud_max": 5})

    original = materialize_coverage(conn, original_spec, AS_OF)
    stricter = materialize_coverage(conn, stricter_spec, AS_OF)

    assert stricter_spec.version == original_spec.version
    stored_count = conn.execute("SELECT count(*) FROM coverage_snapshot").fetchone()[0]
    assert stored_count == 2, "stricter cloud_max overwrote the original snapshot"
    assert stricter.snapshot_id != original.snapshot_id

    stored_totals = dict(
        conn.execute(
            "SELECT snapshot_id, total_area_km2 FROM coverage_snapshot"
        ).fetchall()
    )
    assert stored_totals[original.snapshot_id] == pytest.approx(original.total_area_km2)
    assert stored_totals[stricter.snapshot_id] == pytest.approx(0)


def test_shared_full_spec_fingerprint_is_cloud_sensitive_and_date_independent() -> None:
    original = area_spec()
    stricter = original.model_copy(update={"cloud_max": 5})

    assert canonical_spec_fingerprint(original) != canonical_spec_fingerprint(stricter)
    assert canonical_spec_fingerprint(original) == canonical_spec_fingerprint(
        original.model_copy(deep=True)
    )


def test_second_zone_for_geometry_version_is_rejected_without_breaking_m0(
    postgis_schema,
) -> None:
    conn = postgis_schema

    with pytest.raises(UniqueViolation):
        conn.execute(
            """
            INSERT INTO stat_zone (zone_id, geometry_version, geom)
            VALUES (
                'zone-2', 'geometry-v1',
                ST_GeomFromText('POLYGON((121 31,121.01 31,121.01 31.01,121 31.01,121 31))', 4490)
            )
            """
        )
    conn.rollback()

    snapshot = materialize_coverage(conn, area_spec(), AS_OF)

    assert snapshot.total_area_km2 == pytest.approx(1.068, abs=0.01)


def test_coverage_sql_preserves_order_and_uses_geography_area() -> None:
    area_arguments = re.findall(r"ST_Area\(([^)]*)\)", COVERAGE_SQL)

    assert len(area_arguments) == 4
    assert all(argument == "geom::geography" for argument in area_arguments)
    assert "ST_Area(geometry)" not in COVERAGE_SQL

    make_valid = COVERAGE_SQL.index("ST_MakeValid(geom)")
    quality_filter = COVERAGE_SQL.index("AND cloud <=")
    union = COVERAGE_SQL.index("ST_Union(geom ORDER BY scene_id)")
    clip = COVERAGE_SQL.index("ST_Intersection(comm_union.geom")
    area = COVERAGE_SQL.index("ST_Area(geom::geography)")
    assert make_valid < quality_filter < union < clip < area


def test_albers_fails_fast_before_using_connection() -> None:
    class ConnectionMustNotBeUsed:
        def execute(self, *args, **kwargs):
            raise AssertionError("connection used before area_method validation")

    spec = area_spec().model_copy(update={"area_method": "albers"})

    with pytest.raises(NotImplementedError, match="projection/SRID"):
        materialize_coverage(ConnectionMustNotBeUsed(), spec, AS_OF)


def test_nonzero_grid_size_fails_fast_before_using_connection() -> None:
    class ConnectionMustNotBeUsed:
        def execute(self, *args, **kwargs):
            raise AssertionError("connection used before grid_size_m validation")

    spec = area_spec().model_copy(update={"grid_size_m": Decimal("0.01")})

    with pytest.raises(ValueError, match="grid_size_m.*0"):
        materialize_coverage(ConnectionMustNotBeUsed(), spec, AS_OF)
