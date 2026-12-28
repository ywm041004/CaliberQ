"""Approved lexical meanings; ambiguity is resolved before metric execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class MetricBinding:
    operation: Literal["materialize_coverage", "compare_snapshots"]
    evidence_provider: Literal["postgis_attribution"] | None = None


@dataclass(frozen=True)
class Meaning:
    iri: str
    definition: str
    stage: str
    binding: MetricBinding | None = None


@dataclass(frozen=True)
class ClarifyRequired:
    term: str
    stage: str
    candidates: tuple[Meaning, ...]


@dataclass(frozen=True)
class UnknownTerm:
    term: str
    stage: str


@dataclass(frozen=True)
class LexicalEntry:
    term: str
    stage: str
    meaning_iri: str


@dataclass(frozen=True)
class SemanticRegistry:
    meanings: tuple[Meaning, ...]
    lexical_entries: tuple[LexicalEntry, ...]

    def resolve_meaning(
        self, term: str, stage: str
    ) -> Meaning | ClarifyRequired | UnknownTerm:
        normalized_term = term.strip()
        candidates: list[Meaning] = []
        seen_iris: set[str] = set()
        for entry in self.lexical_entries:
            if entry.term != normalized_term or entry.stage != stage:
                continue
            if entry.meaning_iri in seen_iris:
                continue
            meaning = next(
                (
                    item
                    for item in self.meanings
                    if item.iri == entry.meaning_iri and item.stage == stage
                ),
                None,
            )
            if meaning is not None:
                candidates.append(meaning)
                seen_iris.add(meaning.iri)

        if not candidates:
            return UnknownTerm(term=normalized_term, stage=stage)
        if len(candidates) > 1:
            return ClarifyRequired(
                term=normalized_term,
                stage=stage,
                candidates=tuple(candidates),
            )
        return candidates[0]


_TASK_PHASE_MONTH = Meaning(
    iri="urn:onto-query:task-phase-month",
    definition="任务时相所在的自然月",
    stage="亚米主时相",
)
_ACQUISITION_MONTH = Meaning(
    iri="urn:onto-query:acquisition-month",
    definition="卫星影像实际拍摄日期所在的自然月",
    stage="亚米主时相",
)
_EFFECTIVE_COVERAGE = Meaning(
    iri="urn:onto-query:effective-coverage",
    definition="按已批准 AreaMetricSpec 物化的有效覆盖快照",
    stage="亚米主时相",
    binding=MetricBinding("materialize_coverage"),
)
_COVERAGE_COMPARISON = Meaning(
    iri="urn:onto-query:coverage-comparison",
    definition="同口径两期有效覆盖快照的确定性对比",
    stage="亚米主时相",
    binding=MetricBinding(
        "compare_snapshots", evidence_provider="postgis_attribution"
    ),
)

DEFAULT_REGISTRY = SemanticRegistry(
    meanings=(
        _TASK_PHASE_MONTH,
        _ACQUISITION_MONTH,
        _EFFECTIVE_COVERAGE,
        _COVERAGE_COMPARISON,
    ),
    lexical_entries=(
        LexicalEntry("月", "亚米主时相", _TASK_PHASE_MONTH.iri),
        LexicalEntry("月", "亚米主时相", _ACQUISITION_MONTH.iri),
        LexicalEntry("覆盖", "亚米主时相", _EFFECTIVE_COVERAGE.iri),
        LexicalEntry("覆盖", "亚米主时相", _COVERAGE_COMPARISON.iri),
        LexicalEntry("累计有效覆盖", "亚米主时相", _EFFECTIVE_COVERAGE.iri),
        LexicalEntry("有效覆盖", "亚米主时相", _EFFECTIVE_COVERAGE.iri),
        LexicalEntry("覆盖变化", "亚米主时相", _COVERAGE_COMPARISON.iri),
    ),
)


def resolve_meaning(
    term: str, stage: str
) -> Meaning | ClarifyRequired | UnknownTerm:
    return DEFAULT_REGISTRY.resolve_meaning(term, stage)
