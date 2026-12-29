"""Controlled, parameterized live metadata queries against ry-cloud."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from onto_query.live.connection import connect_business
from onto_query.ontology.semantics import load_business_semantics
from onto_query.sqlguard.gateway import assert_read_only_select


_BUSINESS_SEMANTICS = load_business_semantics()


class LiveFilters(BaseModel):
    from_date: date = date(2026, 12, 1)
    to_date: date = date(2026, 12, 8)
    cloud_max: float = Field(default=20, ge=0, le=100)
    resolution_min: float = Field(default=0, ge=0)
    resolution_max: float = Field(default=1, gt=0, le=100)
    providers: tuple[str, ...] = ()
    region_code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    limit: int = 50
    geometry_source: Literal["boundnocld", "bound"] = "boundnocld"
    has_entity: bool | None = None

    @model_validator(mode="after")
    def validate_business_range(self):
        if self.from_date >= self.to_date:
            raise ValueError("from_date must be earlier than to_date")
        if (self.to_date - self.from_date).days > 92:
            raise ValueError("live query time range cannot exceed 92 days")
        if not 1 <= self.limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if self.resolution_min >= self.resolution_max:
            raise ValueError("resolution_min must be smaller than resolution_max")
        if len(self.providers) > 5:
            raise ValueError("at most five providers are allowed")
        for provider in self.providers:
            if not provider or len(provider) > 32 or not all(
                char.isalnum() or char in "_-" for char in provider
            ):
                raise ValueError("invalid provider identifier")
        return self


def _where(filters: LiveFilters) -> tuple[str, dict]:
    clauses = [
        "del_flag = 0",
        "valid = 1",
        "scenetime >= %(from_date)s",
        "scenetime < %(to_date)s",
        f"{_BUSINESS_SEMANTICS.by_key('cloud').sql_expression} <= %(cloud_max)s",
        "resolution > %(resolution_min)s",
        "resolution <= %(resolution_max)s",
    ]
    params = {
        "from_date": filters.from_date,
        "to_date": filters.to_date,
        "cloud_max": filters.cloud_max,
        "resolution_min": filters.resolution_min,
        "resolution_max": filters.resolution_max,
    }
    for index, provider in enumerate(filters.providers):
        key = f"provider_{index}"
        clauses.append(f"provider = %({key})s")
        params[key] = provider
    if filters.region_code:
        clauses.append(
            "NOT ST_IsEmpty(ST_Intersection(ST_MakeValid(COALESCE(boundnocld, bound)), "
            "(SELECT ST_MakeValid(boundary) FROM task_area "
            "WHERE region_code = %(region_code)s LIMIT 1)))"
        )
        params["region_code"] = filters.region_code
    if filters.has_entity is not None:
        rule = _BUSINESS_SEMANTICS.by_key("entity")
        if filters.has_entity:
            clauses.append(rule.sql_true)
        else:
            clauses.append(rule.sql_false)
    return " AND ".join(clauses), params


def build_queries(filters: LiveFilters) -> tuple[str, str]:
    where, params = _where(filters)
    geometry_rule = _BUSINESS_SEMANTICS.by_key("geometry")
    geometry = (
        geometry_rule.sql_expression
        if filters.geometry_source == "boundnocld"
        else "bound"
    )
    if filters.region_code:
        geometry = (
            "ST_Intersection(ST_MakeValid(COALESCE(boundnocld, bound)), "
            "(SELECT ST_MakeValid(boundary) FROM task_area "
            "WHERE region_code = %(region_code)s LIMIT 1))"
        )
    rows_sql = f"""
SELECT id, filename, satellite, scenetime, datatype,
       COALESCE(realcloud, cloud) AS cloud, realcloud, resolution,
       provider, entity, area_sq_km, area_nocld_sq_km,
       COUNT(*) OVER() AS total_count
FROM sat_image_metadata
WHERE {where}
ORDER BY scenetime DESC, id DESC
LIMIT {filters.limit}
"""
    summary_sql = f"""
WITH filtered AS (
    SELECT {geometry} AS geom, filename
    FROM sat_image_metadata
    WHERE {where}
)
SELECT COUNT(*) AS scene_count,
       COUNT(DISTINCT filename) AS filename_count,
       COALESCE(ST_Area(ST_Union(ST_MakeValid(geom))::geography) / 1e6, 0) AS coverage_area_km2
FROM filtered
LIMIT 1
"""
    assert_read_only_select(rows_sql, max_limit=200)
    assert_read_only_select(summary_sql, max_limit=200)
    return rows_sql, summary_sql


def query_live_metadata(filters: LiveFilters) -> dict:
    rows_sql, summary_sql = build_queries(filters)
    _, params = _where(filters)
    with connect_business() as conn:
        rows = conn.execute(rows_sql, params).fetchall()
        summary = conn.execute(summary_sql, params).fetchone()
    if summary is None:
        raise RuntimeError("Live summary query returned no result")
    scene_count, filename_count, coverage_area = summary
    columns = (
        "id", "filename", "satellite", "scenetime", "datatype", "cloud",
        "realcloud", "resolution", "provider", "entity", "area_sq_km",
        "area_nocld_sq_km", "total_count",
    )
    records = [dict(zip(columns, row)) for row in rows]
    semantics = _BUSINESS_SEMANTICS.as_dict()
    return {
        "summary": {
            "scene_count": scene_count,
            "filename_count": filename_count,
            "coverage_area_km2": float(coverage_area or 0),
        },
        "rows": records,
        "total_count": records[0]["total_count"] if records else 0,
        "filters": filters.model_dump(mode="json"),
        "semantics": semantics,
        "sql": {"rows": rows_sql, "summary": summary_sql},
    }
