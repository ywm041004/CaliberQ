from datetime import date
from pathlib import Path

import pytest

from onto_query.live.metadata import LiveFilters, build_queries, query_live_metadata
from onto_query.sqlguard.gateway import assert_read_only_select


def test_live_filters_reject_reversed_dates_and_excessive_limits():
    with pytest.raises(ValueError):
        LiveFilters(from_date=date(2026, 12, 8), to_date=date(2026, 12, 1))
    with pytest.raises(ValueError):
        LiveFilters(limit=201)
    with pytest.raises(ValueError):
        LiveFilters(from_date=date(2026, 1, 1), to_date=date(2027, 1, 1))


def test_generated_live_sql_is_read_only_and_parameterized():
    filters = LiveFilters(providers=("CGST", "LASAC"), limit=5)
    rows_sql, summary_sql = build_queries(filters)
    assert_read_only_select(rows_sql, max_limit=200)
    assert_read_only_select(summary_sql, max_limit=200)
    assert "%(provider_0)s" in rows_sql
    assert "%(provider_1)s" in rows_sql
    assert "CGST" not in rows_sql
    assert "INSERT" not in rows_sql.upper()
    assert "UPDATE" not in rows_sql.upper()
    assert "DELETE" not in rows_sql.upper()


@pytest.mark.skipif(
    not Path(".env.rycloud.local").exists(),
    reason="requires dedicated read-only ry-cloud credentials",
)
def test_live_filters_entity_semantics():
    with_entity = LiveFilters(has_entity=True)
    without_entity = LiveFilters(has_entity=False)
    assert "entity NOT IN (0, 10)" in build_queries(with_entity)[0]
    assert "entity IN (0, 10)" in build_queries(without_entity)[0]


def test_real_rycloud_query_returns_filtered_rows_and_summary():
    result = query_live_metadata(
        LiveFilters(
            from_date=date(2026, 12, 1),
            to_date=date(2026, 12, 8),
            providers=("CGST",),
            limit=5,
        )
    )
    assert result["rows"], "expected real metadata rows in the selected week"
    assert len(result["rows"]) <= 5
    assert result["summary"]["scene_count"] >= len(result["rows"])
    assert result["summary"]["filename_count"] >= 1
    assert result["summary"]["coverage_area_km2"] >= 0
    assert result["total_count"] >= len(result["rows"])
    for row in result["rows"]:
        assert row["provider"] == "CGST"
        assert row["resolution"] <= 1
        assert row["cloud"] <= 20
        assert date(2026, 12, 1) <= row["scenetime"].date() < date(2026, 12, 8)
