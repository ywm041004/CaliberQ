from __future__ import annotations

from typing import TYPE_CHECKING

from onto_query.attribution.types import Comparison
from onto_query.ontology.identity import (
    canonical_spec_fingerprint,
    coverage_snapshot_id,
)
from onto_query.ontology.types import AreaMetricSpec
from onto_query.spatial.coverage import (
    CoverageSnapshot,
    materialize_coverage,
)

if TYPE_CHECKING:
    from psycopg import Connection


DELTAS_SQL = """
WITH inputs AS (
    SELECT
        %(previous_area)s::float8 AS previous_area,
        %(current_area)s::float8 AS current_area,
        %(aligned_previous_area)s::float8 AS aligned_previous_area
), deltas AS (
    SELECT
        current_area - previous_area AS raw_delta,
        current_area - aligned_previous_area AS aligned_delta
    FROM inputs
)
SELECT raw_delta, aligned_delta, raw_delta - aligned_delta
FROM deltas
"""

LOSS_GEOM_SQL = """
SELECT ST_AsEWKT(
    ST_Difference(
        %(previous_geom)s::geometry,
        COALESCE(
            %(current_geom)s::geometry,
            ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4490)
        )
    )
)
"""

PROGRESS_GEOM_SQL = """
SELECT
    ST_AsEWKT(
        ST_Difference(
            COALESCE(
                %(current_geom)s::geometry,
                ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4490)
            ),
            COALESCE(
                %(previous_geom)s::geometry,
                ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4490)
            )
        )
    ),
    ST_AsEWKT(
        ST_Difference(
            (
                SELECT ST_MakeValid(geom)
                FROM stat_zone
                WHERE geometry_version = %(geometry_version)s
            ),
            COALESCE(
                %(current_geom)s::geometry,
                ST_GeomFromText('GEOMETRYCOLLECTION EMPTY', 4490)
            )
        )
    )
"""


def _calculate_deltas(
    conn: Connection,
    previous: CoverageSnapshot,
    current: CoverageSnapshot,
    aligned_previous: CoverageSnapshot,
) -> tuple[float, float, float]:
    row = conn.execute(
        DELTAS_SQL,
        {
            "previous_area": previous.total_area_km2,
            "current_area": current.total_area_km2,
            "aligned_previous_area": aligned_previous.total_area_km2,
        },
    ).fetchone()
    if row is None:
        raise RuntimeError("PostGIS returned no comparison deltas")
    return row


def compare_snapshots(
    previous: CoverageSnapshot,
    current: CoverageSnapshot,
    spec: AreaMetricSpec,
    *,
    conn: Connection,
) -> Comparison:
    if spec.area_method != "geography":
        raise NotImplementedError(
            "area_method='albers' is not executable until projection/SRID parameters are defined"
        )

    expected_current_id = coverage_snapshot_id(spec, current.as_of)
    expected_fingerprint = canonical_spec_fingerprint(spec)
    if (
        current.snapshot_id != expected_current_id
        or (
            current.spec_fingerprint is not None
            and current.spec_fingerprint != expected_fingerprint
        )
        or current.geometry_version != spec.geometry_version
    ):
        raise ValueError("current snapshot does not match the supplied AreaMetricSpec")

    expected_previous_id = coverage_snapshot_id(spec, previous.as_of)
    caliber_changed = (
        previous.snapshot_id != expected_previous_id
        or (
            previous.spec_fingerprint is not None
            and previous.spec_fingerprint != expected_fingerprint
        )
        or previous.geometry_version != current.geometry_version
    )
    if caliber_changed:
        form = "caliber_change"
        aligned_previous = materialize_coverage(conn, spec, previous.as_of)
    else:
        aligned_previous = previous
        form = (
            "stock_loss"
            if current.total_area_km2 < previous.total_area_km2
            else "progress_gap"
        )

    raw_delta, aligned_delta, caliber_delta = _calculate_deltas(
        conn, previous, current, aligned_previous
    )
    loss_geom = None
    gain_geom = None
    gap_geom = None
    if form == "stock_loss":
        loss_geom = conn.execute(
            LOSS_GEOM_SQL,
            {"previous_geom": previous.geom, "current_geom": current.geom},
        ).fetchone()[0]
    elif form == "progress_gap":
        gain_geom, gap_geom = conn.execute(
            PROGRESS_GEOM_SQL,
            {
                "previous_geom": previous.geom,
                "current_geom": current.geom,
                "geometry_version": spec.geometry_version,
            },
        ).fetchone()
    return Comparison(
        form=form,
        raw_delta_km2=raw_delta,
        aligned_delta_km2=aligned_delta,
        caliber_delta_km2=caliber_delta,
        loss_geom=loss_geom,
        gain_geom=gain_geom,
        gap_geom=gap_geom,
    )
