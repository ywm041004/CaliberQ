"""Canonical specification and snapshot identity shared by all M0 paths."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal

from onto_query.ontology.types import AreaMetricSpec


def _canonical_decimal(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"-0", "0"} else text


def canonical_spec_fingerprint(spec: AreaMetricSpec) -> str:
    """Hash every executable/reporting spec field, excluding snapshot dates."""
    canonical = json.dumps(
        {
            "area_method": spec.area_method,
            "cloud_max": _canonical_decimal(spec.cloud_max),
            "geometry_version": spec.geometry_version,
            "grid_size_m": _canonical_decimal(spec.grid_size_m),
            "off_nadir_max": _canonical_decimal(spec.off_nadir_max),
            "product_levels": sorted(spec.product_levels),
            "required_quality": sorted(spec.required_quality),
            "rounding": spec.rounding,
            "sliver_threshold_m2": _canonical_decimal(spec.sliver_threshold_m2),
            "time_window": {
                "end": spec.time_window.end.isoformat(),
                "start": spec.time_window.start.isoformat(),
            },
            "version": spec.version,
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def coverage_snapshot_id(spec: AreaMetricSpec, as_of: date) -> str:
    """Bind an as-of date to the shared spec fingerprint without redefining it."""
    canonical = json.dumps(
        {
            "as_of": as_of.isoformat(),
            "spec_fingerprint": canonical_spec_fingerprint(spec),
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"coverage:{digest}"
