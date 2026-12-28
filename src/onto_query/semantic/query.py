"""Closed semantic query IR and explicit execution dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

from onto_query.attribution.types import Comparison
from onto_query.ontology.types import AreaMetricSpec
from onto_query.semantic.registry import SemanticRegistry
from onto_query.spatial.coverage import CoverageSnapshot

if TYPE_CHECKING:
    from psycopg import Connection


class SemanticQuery(BaseModel):
    """A semantic request; executable and authorization fields are forbidden."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )

    term: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    as_of: date
    previous_as_of: date | None = None
    selected_meaning_iri: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_chronology(self):
        if self.previous_as_of is not None and self.previous_as_of > self.as_of:
            raise ValueError("previous_as_of must be on or before as_of")
        return self


@dataclass(frozen=True)
class QueryContext:
    conn: Connection = field(repr=False)
    spec: AreaMetricSpec
    registry: SemanticRegistry
    # Approved history only; callers cannot inject it through SemanticQuery.
    # None explicitly declares that the current spec is also the previous spec.
    previous_spec: AreaMetricSpec | None = None


@dataclass(frozen=True)
class MetricResult:
    meaning_iri: str
    snapshot: CoverageSnapshot
    previous_snapshot: CoverageSnapshot | None = None
    comparison: Comparison | None = None
