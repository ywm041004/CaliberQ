from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from onto_query.ontology.identity import (
    canonical_spec_fingerprint,
    coverage_snapshot_id,
)
from onto_query.ontology.types import AreaMetricSpec

if TYPE_CHECKING:
    from psycopg import Connection


@dataclass(frozen=True)
class CoverageSnapshot:
    snapshot_id: str
    geometry_version: str
    comm_area_km2: float
    pub_area_km2: float
    total_area_km2: float
    overlap_area_km2: float
    geom: str | None
    as_of: date
    spec_fingerprint: str | None = None


COVERAGE_SQL = """
INSERT INTO coverage_snapshot (
    snapshot_id,
    spec_fingerprint,
    spec_version,
    geometry_version,
    as_of,
    grid_size_m,
    comm_area_km2,
    pub_area_km2,
    total_area_km2,
    overlap_area_km2,
    geom
)
WITH valid_scene AS (
    SELECT
        scene_id,
        scene_kind,
        acquired_on,
        cloud,
        off_nadir,
        quality_flags,
        product_level,
        geometry_version,
        ST_MakeValid(geom) AS geom
    FROM scene
),
eligible_scene AS (
    SELECT scene_id, scene_kind, geom
    FROM valid_scene
    WHERE geometry_version = %(geometry_version)s
      AND acquired_on BETWEEN %(window_start)s AND %(window_end)s
      AND acquired_on <= %(as_of)s
      AND cloud <= %(cloud_max)s
      AND off_nadir <= %(off_nadir_max)s
      AND quality_flags @> %(required_quality)s::text[]
      AND product_level = ANY(%(product_levels)s::text[])
),
stat_zone AS (
    SELECT ST_MakeValid(geom) AS geom
    FROM stat_zone
    WHERE geometry_version = %(geometry_version)s
),
comm_union AS (
    SELECT ST_Union(geom ORDER BY scene_id) AS geom
    FROM eligible_scene
    WHERE scene_kind = 'comm'
),
pub_union AS (
    SELECT ST_Union(geom ORDER BY scene_id) AS geom
    FROM eligible_scene
    WHERE scene_kind = 'pub'
),
total_union AS (
    SELECT ST_Union(geom ORDER BY scene_id) AS geom
    FROM eligible_scene
),
comm_clip AS (
    SELECT ST_Intersection(comm_union.geom, stat_zone.geom) AS geom
    FROM comm_union CROSS JOIN stat_zone
),
pub_clip AS (
    SELECT ST_Intersection(pub_union.geom, stat_zone.geom) AS geom
    FROM pub_union CROSS JOIN stat_zone
),
total_clip AS (
    SELECT ST_Intersection(total_union.geom, stat_zone.geom) AS geom
    FROM total_union CROSS JOIN stat_zone
),
overlap_clip AS (
    SELECT ST_Intersection(comm_clip.geom, pub_clip.geom) AS geom
    FROM comm_clip CROSS JOIN pub_clip
)
SELECT
    %(snapshot_id)s,
    %(spec_fingerprint)s,
    %(spec_version)s,
    %(geometry_version)s,
    %(as_of)s,
    %(grid_size_m)s,
    COALESCE((SELECT ST_Area(geom::geography) / 1e6 FROM comm_clip), 0),
    COALESCE((SELECT ST_Area(geom::geography) / 1e6 FROM pub_clip), 0),
    COALESCE((SELECT ST_Area(geom::geography) / 1e6 FROM total_clip), 0),
    COALESCE((SELECT ST_Area(geom::geography) / 1e6 FROM overlap_clip), 0),
    (SELECT ST_AsEWKT(geom) FROM total_clip)
WHERE EXISTS (SELECT 1 FROM stat_zone)
ON CONFLICT (snapshot_id) DO UPDATE SET
    spec_fingerprint = EXCLUDED.spec_fingerprint,
    spec_version = EXCLUDED.spec_version,
    geometry_version = EXCLUDED.geometry_version,
    as_of = EXCLUDED.as_of,
    grid_size_m = EXCLUDED.grid_size_m,
    comm_area_km2 = EXCLUDED.comm_area_km2,
    pub_area_km2 = EXCLUDED.pub_area_km2,
    total_area_km2 = EXCLUDED.total_area_km2,
    overlap_area_km2 = EXCLUDED.overlap_area_km2,
    geom = EXCLUDED.geom
RETURNING
    snapshot_id,
    geometry_version,
    comm_area_km2,
    pub_area_km2,
    total_area_km2,
    overlap_area_km2,
    ST_AsEWKT(geom),
    as_of,
    spec_fingerprint
"""


def validate_executable_spec(spec: AreaMetricSpec) -> None:
    """Reject unimplemented M0 execution semantics before any database I/O."""
    if spec.grid_size_m != 0:
        raise ValueError("grid_size_m must be 0 in M0; nonzero grids are not implemented")
    if spec.area_method != "geography":
        raise NotImplementedError(
            "area_method='albers' is not executable until projection/SRID parameters are defined"
        )


def materialize_coverage(
    conn: Connection, spec: AreaMetricSpec, as_of: date
) -> CoverageSnapshot:
    validate_executable_spec(spec)

    snapshot_id = coverage_snapshot_id(spec, as_of)
    row = conn.execute(
        COVERAGE_SQL,
        {
            "snapshot_id": snapshot_id,
            "spec_fingerprint": canonical_spec_fingerprint(spec),
            "spec_version": spec.version,
            "geometry_version": spec.geometry_version,
            "as_of": as_of,
            "grid_size_m": spec.grid_size_m,
            "window_start": spec.time_window.start,
            "window_end": spec.time_window.end,
            "cloud_max": spec.cloud_max,
            "off_nadir_max": spec.off_nadir_max,
            "required_quality": sorted(spec.required_quality),
            "product_levels": sorted(spec.product_levels),
        },
    ).fetchone()
    if row is None:
        raise RuntimeError("No statistical zone exists for the requested geometry version")
    return CoverageSnapshot(*row)
