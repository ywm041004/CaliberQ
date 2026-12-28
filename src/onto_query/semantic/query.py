"""Closed semantic query IR and explicit execution dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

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


@dataclass(frozen=True)
class QueryContext:
    conn: Connection = field(repr=False)
    spec: AreaMetricSpec
    registry: SemanticRegistry


@dataclass(frozen=True)
class MetricResult:
    meaning_iri: str
    snapshot: CoverageSnapshot
    previous_snapshot: CoverageSnapshot | None = None
    comparison: Comparison | None = None
