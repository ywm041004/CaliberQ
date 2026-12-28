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
    model_serializer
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


linkml_meta = LinkMLMeta({'default_prefix': 'area_metric',
     'default_range': 'string',
     'description': 'Declares the versioned filters and deterministic parameters '
                    'used by spatial coverage materialization. Geography is '
                    'executable in M0; Albers is reserved for a future execution '
                    'implementation with explicit projection parameters.',
     'id': 'https://w3id.org/onto-query/area_metric',
     'imports': ['linkml:types'],
     'name': 'area_metric',
     'prefixes': {'area_metric': {'prefix_prefix': 'area_metric',
                                  'prefix_reference': 'https://w3id.org/onto-query/area_metric/'},
                  'linkml': {'prefix_prefix': 'linkml',
                             'prefix_reference': 'https://w3id.org/linkml/'}},
     'source_file': 'src\\onto_query\\ontology\\area_metric.linkml.yaml',
     'title': 'Versioned area metric specification'} )


class DateRange(ConfiguredBaseModel):
    """
    Inclusive calendar date bounds for source scene selection.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'from_schema': 'https://w3id.org/onto-query/area_metric',
         'title': 'Date range'})

    start: date = Field(default=..., description="""First acquisition date in the inclusive scene time window.""", json_schema_extra = { "linkml_meta": {'domain_of': ['DateRange']} })
    end: date = Field(default=..., description="""Last acquisition date in the inclusive scene time window.""", json_schema_extra = { "linkml_meta": {'domain_of': ['DateRange']} })


class AreaMetricSpec(ConfiguredBaseModel):
    """
    Immutable, versioned inputs for deterministic area calculation.
    """
    linkml_meta: ClassVar[LinkMLMeta] = LinkMLMeta({'from_schema': 'https://w3id.org/onto-query/area_metric',
         'title': 'Area metric specification'})

    version: str = Field(default=..., description="""Immutable semantic version of this area metric specification.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    geometry_version: str = Field(default=..., description="""Version of the geometry inputs used for coverage calculation.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    cloud_max: Decimal = Field(default=..., description="""Maximum acceptable scene cloud percentage.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    off_nadir_max: Decimal = Field(default=..., description="""Maximum acceptable scene off-nadir angle in degrees.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    time_window: DateRange = Field(default=..., description="""Inclusive acquisition date bounds for eligible scenes.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    required_quality: set[str] = Field(default=..., description="""Quality flags that every eligible scene must carry.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    product_levels: set[str] = Field(default=..., description="""Source scene product levels admitted by this specification.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    area_method: Literal["geography", "albers"] = Field(default=..., description="""Area calculation method; only geography is executable in M0.""", json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec'], 'equals_string_in': ['geography', 'albers']} })
    grid_size_m: Decimal = Field(default=..., description="""Geometry snapping grid size in meters.""", ge=0, json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    sliver_threshold_m2: Decimal = Field(default=..., description="""Threshold in square meters for separately reported slivers.""", ge=0, json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })
    rounding: int = Field(default=..., description="""Number of decimal places retained in reported metric values.""", ge=0, json_schema_extra = { "linkml_meta": {'domain_of': ['AreaMetricSpec']} })


# Model rebuild
# see https://pydantic-docs.helpmanual.io/usage/models/#rebuilding-a-model
DateRange.model_rebuild()
AreaMetricSpec.model_rebuild()
