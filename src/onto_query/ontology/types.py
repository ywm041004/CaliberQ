from __future__ import annotations

import re
import sys
from datetime import (
    date,
    datetime,
    time
)
from decimal import Decimal
from enum import Enum
from typing import (
    Any,
    ClassVar,
    Literal,
    Optional,
    Union
)

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator
)


metamodel_version = "1.12.0"
version = "1.0.0"


class ConfiguredBaseModel(BaseModel):
    model_config = ConfigDict(
        serialize_by_alias = True,
        validate_by_name = True,
        validate_assignment = True,
        validate_default = True,
        extra = "forbid",
        arbitrary_types_allowed = True,
        use_enum_values = True,
        strict = False,
    )





class LinkMLMeta(RootModel):
    root: dict[str, Any] = {}
    model_config = ConfigDict(frozen=True)

    def __getattr__(self, key:str):
        return getattr(self.root, key)

    def __getitem__(self, key:str):
        return self.root[key]

    def __setitem__(self, key:str, value):
        self.root[key] = value

    def __contains__(self, key:str) -> bool:
        return key in self.root


linkml_meta = None


class DateRange(ConfiguredBaseModel):
    """
    Inclusive calendar date bounds for source scene selection.
    """
    start: date = Field(default=..., description="""First acquisition date in the inclusive scene time window.""")
    end: date = Field(default=..., description="""Last acquisition date in the inclusive scene time window.""")

    @model_validator(mode="after")
    def validate_chronology(self):
        """Reject reversed inclusive date bounds at the generated model boundary."""
        if self.start > self.end:
            raise ValueError("start must be on or before end")
        return self


class AreaMetricSpec(ConfiguredBaseModel):
    """
    Immutable, versioned inputs for deterministic area calculation.
    """
    version: str = Field(default=..., description="""Immutable semantic version of this area metric specification.""")
    geometry_version: str = Field(default=..., description="""Version of the geometry inputs used for coverage calculation.""")
    cloud_max: Decimal = Field(default=..., description="""Maximum acceptable scene cloud percentage.""")
    off_nadir_max: Decimal = Field(default=..., description="""Maximum acceptable scene off-nadir angle in degrees.""")
    time_window: DateRange = Field(default=..., description="""Inclusive acquisition date bounds for eligible scenes.""")
    required_quality: set[str] = Field(default=..., description="""Quality flags that every eligible scene must carry.""")
    product_levels: set[str] = Field(default=..., description="""Source scene product levels admitted by this specification.""")
    area_method: Literal["geography", "albers"] = Field(default=..., description="""Area calculation method; only geography is executable in M0.""")
    grid_size_m: Decimal = Field(default=..., description="""Disabled in M0; nonzero geometry snapping grids fail fast.""", ge=0, le=0)
    sliver_threshold_m2: Decimal = Field(default=..., description="""Threshold in square meters for separately reported slivers.""", ge=0)
    rounding: int = Field(default=..., description="""Number of decimal places retained in reported metric values.""", ge=0)


# Model rebuild
# see https://pydantic-docs.helpmanual.io/usage/models/#rebuilding-a-model
DateRange.model_rebuild()
AreaMetricSpec.model_rebuild()
