from pathlib import Path

import yaml

from onto_query.ontology.types import AreaMetricSpec


def load_area_metric_spec(path: Path) -> AreaMetricSpec:
    """Load and validate one versioned area metric YAML document."""
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AreaMetricSpec.model_validate(payload)
