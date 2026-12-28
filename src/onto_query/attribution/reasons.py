from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from onto_query.attribution.closure import (
    AttributionResult,
    ReasonBucket,
    close_attribution,
)
from onto_query.attribution.types import Comparison

if TYPE_CHECKING:
    from psycopg import Connection


LOSS_REASON_PRIORITY = (
    "zone_removed",
    "quality_tightened",
    "quality_rejected",
    "ledger_correction",
    "other",
)

GAP_STATUS_PRIORITY = (
    "unplanned",
    "not_acquired",
    "processing_backlog",
    "quality_rework",
    "produced_not_distributed",
    "outside_window",
)

_SPLIT_BUCKET_SQL = """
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
), input_raw AS (
    SELECT ST_GeomFromEWKT(value) AS geom, ordinality
    FROM unnest(%(input_geoms)s::text[]) WITH ORDINALITY
        AS input_geom(value, ordinality)
), inputs AS (
    SELECT
        ST_MakeValid(
            CASE
                WHEN ST_SRID(geom) = 0 THEN ST_SetSRID(geom, 4490)
                ELSE geom
            END
        ) AS geom,
        ordinality
    FROM input_raw
), input_union AS (
    SELECT ST_Union(geom ORDER BY ordinality) AS geom
    FROM inputs
), candidate AS (
    SELECT ST_Intersection(input_union.geom, target.geom) AS geom
    FROM input_union CROSS JOIN target
), prior AS (
    SELECT %(assigned_geom)s::geometry AS geom
), assigned AS (
    SELECT
        CASE
            WHEN prior.geom IS NULL THEN candidate.geom
            ELSE ST_Difference(candidate.geom, prior.geom)
        END AS geom
    FROM candidate CROSS JOIN prior
), parts AS (
    SELECT (ST_Dump(ST_CollectionExtract(assigned.geom, 3))).geom AS geom
    FROM assigned
), classified AS (
    SELECT geom, ST_Area(geom::geography) < %(sliver_threshold_m2)s AS is_sliver
    FROM parts
), summary AS (
    SELECT
        ST_Union(geom) FILTER (WHERE NOT is_sliver) AS kept_geom,
        ST_Union(geom) FILTER (WHERE is_sliver) AS sliver_geom
    FROM classified
)
SELECT
    ST_AsEWKT(summary.kept_geom),
    COALESCE(ST_Area(summary.kept_geom::geography) / 1e6, 0),
    COALESCE(ST_Area(summary.sliver_geom::geography) / 1e6, 0),
    ST_AsEWKT(
        CASE
            WHEN prior.geom IS NULL THEN assigned.geom
            ELSE ST_Union(prior.geom, assigned.geom)
        END
    )
FROM assigned CROSS JOIN prior CROSS JOIN summary
"""


def _evidence_ids(row: Mapping[str, object]) -> list[str]:
    ids: list[str] = []
    if "evidence_id" in row:
        value = row["evidence_id"]
        if not isinstance(value, str):
            raise TypeError("evidence_id must be a string")
        ids.append(value)
    if "evidence_ids" in row:
        values = row["evidence_ids"]
        if isinstance(values, (str, bytes)) or not isinstance(values, Iterable):
            raise TypeError("evidence_ids must be an iterable of strings")
        for value in values:
            if not isinstance(value, str):
                raise TypeError("evidence_ids must contain only strings")
            if value not in ids:
                ids.append(value)
    return ids


def _group_rows(
    rows: Iterable[Mapping[str, object]], category_key: str, priority: tuple[str, ...]
) -> tuple[dict[str, dict[str, object]], list[str]]:
    groups: dict[str, dict[str, object]] = {}
    result_evidence_ids: list[str] = []
    for row in rows:
        category = row[category_key]
        if category not in priority:
            raise ValueError(f"Unsupported {category_key}: {category!r}")
        geom = row["geom"]
        if not isinstance(geom, str):
            raise TypeError("geom must be a WKT or EWKT string")
        evidence_ids = _evidence_ids(row)
        for evidence_id in evidence_ids:
            if evidence_id not in result_evidence_ids:
                result_evidence_ids.append(evidence_id)
        group = groups.setdefault(category, {"geoms": [], "evidence_ids": []})
        group["geoms"].append(geom)
        for evidence_id in evidence_ids:
            if evidence_id not in group["evidence_ids"]:
                group["evidence_ids"].append(evidence_id)
    return groups, result_evidence_ids


def _attribute(
    target_geom: str,
    rows: Iterable[Mapping[str, object]],
    category_key: str,
    priority: tuple[str, ...],
    conn: Connection,
    sliver_threshold_m2: float,
) -> AttributionResult:
    groups, result_evidence_ids = _group_rows(
        rows, category_key, priority
    )
    buckets: list[ReasonBucket] = []
    sliver_areas: list[float] = []
    assigned_geom: str | None = None
    for category in priority:
        if category not in groups:
            continue
        group = groups[category]
        bucket_geom, area_km2, sliver_area, assigned_geom = conn.execute(
            _SPLIT_BUCKET_SQL,
            {
                "target_geom": target_geom,
                "input_geoms": group["geoms"],
                "assigned_geom": assigned_geom,
                "sliver_threshold_m2": sliver_threshold_m2,
            },
        ).fetchone()
        sliver_areas.append(sliver_area)
        if bucket_geom is not None:
            buckets.append(
                ReasonBucket(
                    category=category,
                    area_km2=area_km2,
                    geom=bucket_geom,
                    evidence_ids=group["evidence_ids"],
                )
            )
    sliver_area, residual_km2, closed = close_attribution(
        conn,
        target_geom,
        [bucket.area_km2 for bucket in buckets],
        sliver_areas,
    )
    return AttributionResult(
        buckets=buckets,
        residual_km2=residual_km2,
        sliver_area_km2=sliver_area,
        closed=closed,
        evidence_ids=result_evidence_ids,
    )


def attribute_loss(
    comparison: Comparison,
    cause_rows: Iterable[Mapping[str, object]],
    *,
    conn: Connection,
    sliver_threshold_m2: float = 10,
) -> AttributionResult:
    if comparison.form != "stock_loss" or comparison.loss_geom is None:
        raise ValueError("attribute_loss requires a stock_loss comparison with loss_geom")
    return _attribute(
        comparison.loss_geom,
        cause_rows,
        "reason",
        LOSS_REASON_PRIORITY,
        conn,
        sliver_threshold_m2,
    )


def attribute_gap(
    comparison: Comparison,
    status_rows: Iterable[Mapping[str, object]],
    *,
    conn: Connection,
    sliver_threshold_m2: float = 10,
) -> AttributionResult:
    if comparison.form != "progress_gap" or comparison.gap_geom is None:
        raise ValueError("attribute_gap requires a progress_gap comparison with gap_geom")
    return _attribute(
        comparison.gap_geom,
        status_rows,
        "status",
        GAP_STATUS_PRIORITY,
        conn,
        sliver_threshold_m2,
    )
