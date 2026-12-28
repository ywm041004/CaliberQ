from dataclasses import dataclass
from typing import Literal


ComparisonForm = Literal["caliber_change", "stock_loss", "progress_gap"]


@dataclass(frozen=True)
class Comparison:
    form: ComparisonForm
    raw_delta_km2: float
    aligned_delta_km2: float
    caliber_delta_km2: float
    loss_geom: str | None = None
    gain_geom: str | None = None
    gap_geom: str | None = None
