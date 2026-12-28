from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from onto_query.ontology.loader import load_area_metric_spec


def valid_v1_payload() -> dict:
    return {
        "version": "v1",
        "geometry_version": "geometry-v1",
        "cloud_max": 20,
        "off_nadir_max": 30,
        "time_window": {
            "start": "2026-01-01",
            "end": "2026-12-31",
        },
        "required_quality": ["good"],
        "product_levels": ["L2"],
        "area_method": "geography",
        "grid_size_m": 0,
        "sliver_threshold_m2": 10,
        "rounding": 6,
    }


def write_spec(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "area_metric.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


@pytest.mark.parametrize("required_field", ["area_method", "geometry_version"])
def test_missing_required_fields_raise_validation_error(
    tmp_path: Path, required_field: str
) -> None:
    payload = valid_v1_payload()
    del payload[required_field]

    with pytest.raises(ValidationError):
        load_area_metric_spec(write_spec(tmp_path, payload))


def test_negative_grid_size_raises_validation_error(tmp_path: Path) -> None:
    payload = valid_v1_payload()
    payload["grid_size_m"] = -0.01

    with pytest.raises(ValidationError):
        load_area_metric_spec(write_spec(tmp_path, payload))


def test_nonzero_grid_size_raises_validation_error(tmp_path: Path) -> None:
    payload = valid_v1_payload()
    payload["grid_size_m"] = 0.01

    with pytest.raises(ValidationError, match="grid_size_m"):
        load_area_metric_spec(write_spec(tmp_path, payload))


def test_loads_valid_v1_spec_with_decimal_values(tmp_path: Path) -> None:
    spec = load_area_metric_spec(write_spec(tmp_path, valid_v1_payload()))

    assert spec.cloud_max == Decimal("20")
    assert spec.sliver_threshold_m2 == Decimal("10")
    assert spec.required_quality == {"good"}
    assert spec.product_levels == {"L2"}


def test_reversed_date_range_raises_generated_model_validation_error(
    tmp_path: Path,
) -> None:
    payload = valid_v1_payload()
    payload["time_window"] = {"start": "2027-01-01", "end": "2026-01-01"}

    with pytest.raises(ValidationError, match="start.*end"):
        load_area_metric_spec(write_spec(tmp_path, payload))
