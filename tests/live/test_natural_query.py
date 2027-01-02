from datetime import date

import pytest

from onto_query.live.natural import parse_natural_query, execute_natural_query


@pytest.mark.parametrize(
    "text,expected_from,expected_to",
    [
        ("26年8月份元数据有多少", date(2026, 8, 1), date(2026, 9, 1)),
        ("2026年8月有多少景", date(2026, 8, 1), date(2026, 9, 1)),
        ("26年8月份有多少元数据", date(2026, 8, 1), date(2026, 9, 1)),
        ("2026年10月份有多少条元数据", date(2026, 10, 1), date(2026, 11, 1)),
        ("26年12月1号到12月8号有多少景", date(2026, 12, 1), date(2026, 12, 8)),
    ],
)
def test_parse_month_and_count_queries(text, expected_from, expected_to):
    parsed = parse_natural_query(text)
    assert parsed.metric == "scene_count"
    assert parsed.from_date == expected_from
    assert parsed.to_date == expected_to


def test_parse_cloud_resolution_provider_filters():
    parsed = parse_natural_query("26年8月云量小于20分辨率1米以内的CGST数据有多少")
    assert parsed.cloud_max == 20
    assert parsed.resolution_max == 1
    assert parsed.providers == ("CGST",)


def test_parse_area_query_uses_coverage_area():
    parsed = parse_natural_query("26年8月份覆盖面积是多少")
    assert parsed.metric == "coverage_area_km2"


def test_unknown_query_raises():
    with pytest.raises(ValueError, match="无法解析"):
        parse_natural_query("随便说点什么")


def test_parse_entity_semantics():
    with_entity = parse_natural_query("26年8月份有实体的元数据有多少")
    assert with_entity.has_entity is True
    without_entity = parse_natural_query("26年8月份无实体的元数据有多少")
    assert without_entity.has_entity is False


def test_real_natural_query_with_entity_filter():
    result = execute_natural_query("26年8月份有实体的元数据有多少")
    assert result["filters"]["has_entity"] is True
    assert "0 或 10" in result["semantics"]["entity"]
    assert "无实体" in result["semantics"]["entity"]
    assert "有实体" in result["semantics"]["entity"]
    assert "entity NOT IN (0, 10)" in result["sql"]["summary"]
    assert result["value"] >= 0


def test_real_natural_query_august_2026_scene_count():
    result = execute_natural_query("26年8月份元数据有多少")
    assert result["metric"] == "scene_count"
    assert result["value"] >= 0
    assert result["filters"]["from_date"] == "2026-08-01"
    assert result["filters"]["to_date"] == "2026-09-01"
    assert "COUNT" in result["sql"]["summary"].upper()
    assert "sat_image_metadata" in result["sql"]["summary"]
