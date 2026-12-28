from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from psycopg import Connection


@dataclass(frozen=True)
class ReasonBucket:
    category: str
    area_km2: float
    geom: str | None
    evidence_ids: list[str]

    @property
    def reason(self) -> str:
        return self.category

    @property
    def status(self) -> str:
        return self.category


@dataclass(frozen=True)
class AttributionResult:
    buckets: list[ReasonBucket]
    residual_km2: float
    sliver_area_km2: float
    closed: bool
    evidence_ids: list[str]


_CLOSURE_SQL = """
WITH target_raw AS (
    SELECT ST_GeomFromEWKT(%(target_geom)s) AS geom
), target AS (
    SELECT ST_MakeValid(
        CASE
            WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 4490)
            ELSE geom
        END
    ) AS geom
    FROM target_raw
), totals AS (
    SELECT
        ST_Area(target.geom::geography) / 1e6 AS target_area,
        COALESCE(
            (SELECT SUM(value) FROM unnest(%(bucket_areas)s::float8[]) AS bucket(value)),
            0
        ) AS bucket_area,
        COALESCE(
            (SELECT SUM(value) FROM unnest(%(sliver_areas)s::float8[]) AS sliver(value)),
            0
        ) AS sliver_area
    FROM target
), closure AS (
    SELECT
        target_area,
        sliver_area,
        target_area - bucket_area - sliver_area AS residual
    FROM totals
)
SELECT
    sliver_area,
    residual,
    CASE
        WHEN target_area = 0 THEN ABS(residual) <= 1e-12
        ELSE ABS(residual) <= target_area * 0.02
    END AS closed
FROM closure
"""


def close_attribution(
    conn: Connection,
    target_geom: str,
    bucket_areas: list[float],
    sliver_areas: list[float],
) -> tuple[float, float, bool]:
    row = conn.execute(
        _CLOSURE_SQL,
        {
            "target_geom": target_geom,
            "bucket_areas": bucket_areas,
            "sliver_areas": sliver_areas,
        },
    ).fetchone()
    if row is None:
        raise RuntimeError("PostGIS returned no attribution closure")
    return row
