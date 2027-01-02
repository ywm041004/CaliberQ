"""Deterministic Chinese natural-language parsing for live metadata queries."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from onto_query.live.metadata import LiveFilters, query_live_metadata


@dataclass(frozen=True)
class ParsedQuery:
    metric: Literal["scene_count", "coverage_area_km2"]
    from_date: date
    to_date: date
    cloud_max: float = 100
    resolution_min: float = 0
    resolution_max: float = 100
    providers: tuple[str, ...] = ()
    region_code: str | None = None
    has_entity: bool | None = None
    raw: str = ""


_PROVIDERS = {"CGST", "LASAC", "SpaceWill", "21AT"}
_METRIC_KEYWORDS = (
    ("覆盖面积", "coverage_area_km2"),
    ("面积", "coverage_area_km2"),
    ("多少景", "scene_count"),
    ("多少条", "scene_count"),
    ("景数", "scene_count"),
    ("数量", "scene_count"),
    ("多少", "scene_count"),
)


def _parse_year_month(text: str) -> tuple[date, date] | None:
    match = re.search(r"(?:(\d{2})年|(\d{4})年)(\d{1,2})月", text)
    if match:
        year = int(match.group(1) or match.group(2))
        if year < 100:
            year += 2000
        month = int(match.group(3))
        if not 1 <= month <= 12:
            return None
        from_date = date(year, month, 1)
        to_date = date(year + (month == 12), (month % 12) + 1, 1)
        return from_date, to_date
    return None


def _parse_date_range(text: str) -> tuple[date, date] | None:
    match = re.search(
        r"(?:(\d{2})年|(\d{4})年)(\d{1,2})月(\d{1,2})[日号]?[到至-](\d{1,2})月(\d{1,2})[日号]?",
        text,
    )
    if not match:
        return None
    year = int(match.group(1) or match.group(2))
    if year < 100:
        year += 2000
    month1, day1, month2, day2 = map(int, match.groups()[2:])
    from_date = date(year, month1, day1)
    to_date = date(year, month2, day2)
    if to_date <= from_date:
        return None
    return from_date, to_date


def _parse_cloud(text: str) -> float:
    match = re.search(r"云量?(?:小于|≤|以内)?(\d{1,3})(?:%|以内)?", text)
    if match:
        value = float(match.group(1))
        return min(value, 100)
    return 100


def _parse_resolution(text: str) -> float:
    match = re.search(r"分辨率?(\d+(?:\.\d+)?)米?(?:以内|以下|小于|≤)", text)
    if match:
        return float(match.group(1))
    if "亚米" in text:
        return 1
    return 100


def parse_natural_query(text: str) -> ParsedQuery:
    text = text.strip()
    if not text:
        raise ValueError("无法解析：问题为空")

    time_range = _parse_date_range(text) or _parse_year_month(text)
    if time_range is None:
        raise ValueError("无法解析：未识别到有效时间范围（如“26年8月”或“2026年12月1日到12月8日”）")

    from_date, to_date = time_range

    metric = None
    for keyword, value in _METRIC_KEYWORDS:
        if keyword in text:
            metric = value
            break
    if metric is None:
        raise ValueError("无法解析：未识别到统计对象（如“多少景”“覆盖面积”）")

    providers = tuple(provider for provider in _PROVIDERS if provider in text)
    cloud_max = _parse_cloud(text)
    resolution_max = _parse_resolution(text)

    has_entity = None
    if "有实体" in text:
        has_entity = True
    elif "无实体" in text:
        has_entity = False

    return ParsedQuery(
        metric=metric,
        from_date=from_date,
        to_date=to_date,
        cloud_max=cloud_max,
        resolution_max=resolution_max,
        providers=providers,
        has_entity=has_entity,
        raw=text,
    )


def execute_natural_query(text: str) -> dict:
    parsed = parse_natural_query(text)
    filters = LiveFilters(
        from_date=parsed.from_date,
        to_date=parsed.to_date,
        cloud_max=parsed.cloud_max,
        resolution_min=parsed.resolution_min,
        resolution_max=parsed.resolution_max,
        providers=parsed.providers,
        has_entity=parsed.has_entity,
        limit=1,
    )
    result = query_live_metadata(filters)
    value = (
        result["summary"]["scene_count"]
        if parsed.metric == "scene_count"
        else result["summary"]["coverage_area_km2"]
    )
    unit = "景" if parsed.metric == "scene_count" else "km²"
    return {
        "raw": parsed.raw,
        "metric": parsed.metric,
        "value": value,
        "unit": unit,
        "conclusion": f"{parsed.raw}：{value} {unit}",
        "filters": result["filters"],
        "semantics": result["semantics"],
        "summary": result["summary"],
        "sql": result["sql"],
    }
