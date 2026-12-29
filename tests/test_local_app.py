from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.local_app import GOLDEN_QUESTION, app


client = TestClient(app)


def test_index_serves_independent_interactive_frontend():
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "智能问数" in response.text
    assert "questionInput" in response.text
    assert "runQuery" in response.text
    assert "runClarification" in response.text
    assert "liveModeButton" in response.text
    assert "runLiveQuery" in response.text
    assert "liveResultContent" in response.text


def test_health_is_public_and_has_no_db_dependency():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_golden_coverage_comparison_runs_on_disposable_postgis_schema():
    response = client.post(
        "/demo/coverage-comparison",
        json={"question": GOLDEN_QUESTION},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["comparison_form"] == "progress_gap"
    assert data["spec_version"] == "coverage-v1"
    assert data["geometry_version"] == "geometry-v1"
    assert data["as_of"] == "2026-06-30"
    assert data["comm_area_km2"] > 0
    assert data["pub_area_km2"] > 0
    assert data["total_area_km2"] > 0
    assert data["overlap_area_km2"] > 0
    assert data["comm_area_km2"] + data["pub_area_km2"] - data["overlap_area_km2"] == data["total_area_km2"]
    assert [item["category"] for item in data["reason_buckets"]] == [
        "unplanned",
        "outside_window",
    ]
    assert data["evidence_ids"]
    assert data["numeric_violations"] == []
    assert "999" not in data["conclusion"]
    assert "未能完全解释" not in data["conclusion"]


def test_clarification_requires_no_database():
    response = client.get("/demo/clarification", params={"term": "月"})
    assert response.status_code == 200
    data = response.json()
    assert data["needs_clarification"] is True
    assert data["conclusion"] is None
    assert len(data["clarification_card"]["candidates"]) == 2


def test_demo_rejects_non_golden_question():
    response = client.post(
        "/demo/coverage-comparison",
        json={"question": "随便给一个数字"},
    )
    assert response.status_code == 400


@pytest.mark.skipif(
    not Path(".env.rycloud.local").exists(),
    reason="requires dedicated read-only ry-cloud credentials",
)
def test_live_natural_query_endpoint_parses_and_executes():
    response = client.post(
        "/live/natural-query",
        json={"question": "26年8月份元数据有多少"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["metric"] == "scene_count"
    assert data["value"] >= 0
    assert data["unit"] == "景"
    assert data["filters"]["from_date"] == "2026-08-01"
    assert data["filters"]["to_date"] == "2026-09-01"
    assert "sat_image_metadata" in data["sql"]["summary"]


def test_live_metadata_endpoint_returns_real_business_rows():
    response = client.post(
        "/live/metadata",
        json={"providers": ["CGST"], "limit": 3},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["rows"]
    assert len(data["rows"]) <= 3
    assert data["summary"]["scene_count"] >= len(data["rows"])
    assert data["summary"]["coverage_area_km2"] >= 0
    assert data["total_count"] >= len(data["rows"])
    assert data["sql"]["rows"].lstrip().startswith("SELECT")
    assert data["filters"]["providers"] == ["CGST"]
