"""Deterministic, result-bound answers for M0 coverage comparisons."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from onto_query.attribution.closure import AttributionResult, ReasonBucket
from onto_query.attribution.reasons import attribute_gap, attribute_loss
from onto_query.attribution.types import ComparisonForm
from onto_query.check.numeric import (
    CheckResult,
    DerivedValue,
    NumericChecker,
    NumericEvidence,
    NumericViolation,
)
from onto_query.check.reconcile import reconcile_four_values
from onto_query.ontology.identity import canonical_spec_fingerprint
from onto_query.semantic.executor import execute_metric_query
from onto_query.semantic.query import MetricResult, QueryContext, SemanticQuery
from onto_query.semantic.registry import ClarifyRequired
from onto_query.sqlguard.gateway import assert_read_only_select


ATTRIBUTION_EVIDENCE_SQL = """
SELECT category, ST_AsEWKT(geom) AS geom, evidence_id,
       COUNT(*) OVER() AS total_count
FROM coverage_attribution_evidence
WHERE spec_version = %(spec_version)s
  AND spec_fingerprint = %(spec_fingerprint)s
  AND geometry_version = %(geometry_version)s
  AND previous_as_of = %(previous_as_of)s
  AND as_of = %(as_of)s
  AND form = %(form)s
ORDER BY evidence_id, category, ST_AsEWKT(geom)
LIMIT 1000
"""


@dataclass(frozen=True)
class CoverageAnswer:
    conclusion: str | None = None
    as_of: date | None = None
    spec_version: str | None = None
    geometry_version: str | None = None
    comm_area_km2: float | None = None
    pub_area_km2: float | None = None
    total_area_km2: float | None = None
    overlap_area_km2: float | None = None
    comparison_form: ComparisonForm | None = None
    reason_buckets: tuple[ReasonBucket, ...] = ()
    residual_km2: float | None = None
    sliver_area_km2: float | None = None
    evidence_ids: tuple[str, ...] = ()
    needs_clarification: bool = False
    clarification_card: ClarifyRequired | None = None
    numeric_violations: tuple[NumericViolation, ...] = ()
    numeric_evidence: NumericEvidence | None = field(default=None, repr=False)


def _registered_evidence_rows(
    query: SemanticQuery, context: QueryContext, result: MetricResult
) -> list[dict[str, object]]:
    meaning = next(
        (
            candidate
            for candidate in context.registry.meanings
            if candidate.iri == result.meaning_iri
        ),
        None,
    )
    if (
        meaning is None
        or meaning.binding is None
        or meaning.binding.evidence_provider != "postgis_attribution"
    ):
        raise ValueError("Meaning has no approved attribution evidence provider")
    comparison = result.comparison
    if comparison is None or query.previous_as_of is None:
        raise ValueError("Coverage comparison evidence requires a completed comparison")

    assert_read_only_select(ATTRIBUTION_EVIDENCE_SQL)
    rows = context.conn.execute(
        ATTRIBUTION_EVIDENCE_SQL,
        {
            "spec_version": context.spec.version,
            "spec_fingerprint": canonical_spec_fingerprint(context.spec),
            "geometry_version": result.snapshot.geometry_version,
            "previous_as_of": query.previous_as_of,
            "as_of": query.as_of,
            "form": comparison.form,
        },
    ).fetchall()
    if rows and rows[0][3] > 1000:
        raise RuntimeError(
            f"Attribution evidence has {rows[0][3]} rows; "
            "refusing truncated attribution beyond 1000 rows"
        )
    category_key = "reason" if comparison.form == "stock_loss" else "status"
    return [
        {
            category_key: category,
            "geom": geom,
            "evidence_id": evidence_id,
        }
        for category, geom, evidence_id, _total_count in rows
    ]


def _attribute(
    query: SemanticQuery, context: QueryContext, result: MetricResult
) -> AttributionResult | None:
    comparison = result.comparison
    if comparison is None:
        raise ValueError("Coverage comparison answer requires a comparison result")
    if comparison.form == "caliber_change":
        return None
    rows = _registered_evidence_rows(query, context, result)
    threshold = float(context.spec.sliver_threshold_m2)
    if comparison.form == "stock_loss":
        return attribute_loss(
            comparison,
            rows,
            conn=context.conn,
            sliver_threshold_m2=threshold,
        )
    return attribute_gap(
        comparison,
        rows,
        conn=context.conn,
        sliver_threshold_m2=threshold,
    )


def _numeric_evidence(
    result: MetricResult, attribution: AttributionResult | None, rounding: int
) -> NumericEvidence:
    snapshot = result.snapshot
    comparison = result.comparison
    if comparison is None:
        raise ValueError("Coverage comparison answer requires a comparison result")
    values = [
        snapshot.comm_area_km2,
        snapshot.pub_area_km2,
        snapshot.total_area_km2,
        snapshot.overlap_area_km2,
        comparison.raw_delta_km2,
        comparison.aligned_delta_km2,
        comparison.caliber_delta_km2,
    ]
    if attribution is not None:
        values.extend(bucket.area_km2 for bucket in attribution.buckets)
        values.extend([attribution.residual_km2, attribution.sliver_area_km2])
    evidence_values = tuple(Decimal(str(value)) for value in values)
    derived = tuple(
        DerivedValue(
            value=_rounded_decimal(value, rounding),
            rule="round",
            sources=(value,),
        )
        for value in evidence_values
    )
    return NumericEvidence(
        values=evidence_values,
        round_precision=rounding,
        derived=derived,
    )


def _rounded_decimal(value, rounding: int) -> Decimal:
    quantum = Decimal(1).scaleb(-rounding)
    return Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP)


def _render_number(value, rounding: int) -> str:
    return format(_rounded_decimal(value, rounding), f".{rounding}f")


def _render_conclusion(
    result: MetricResult, attribution: AttributionResult | None, rounding: int
) -> str:
    snapshot = result.snapshot
    comparison = result.comparison
    if comparison is None:
        raise ValueError("Coverage comparison answer requires a comparison result")
    conclusion = (
        f"本期累计有效覆盖：商业星{_render_number(snapshot.comm_area_km2, rounding)} km²，"
        f"公益星{_render_number(snapshot.pub_area_km2, rounding)} km²，"
        f"合计并集{_render_number(snapshot.total_area_km2, rounding)} km²，"
        f"重叠{_render_number(snapshot.overlap_area_km2, rounding)} km²；"
        f"同口径较上期变化{_render_number(comparison.aligned_delta_km2, rounding)} km²。"
    )
    if comparison.form == "caliber_change":
        return conclusion + "检测到口径或分母变化，不进入业务原因归因。"
    if attribution is None:
        raise ValueError("Business-form comparison requires attribution")
    reasons = (
        "，".join(
            f"{bucket.category}{_render_number(bucket.area_km2, rounding)} km²"
            for bucket in attribution.buckets
        )
        if attribution.buckets
        else "无已登记原因"
    )
    closure = "原因已闭合" if attribution.closed else "未能完全解释"
    return (
        conclusion
        + f"主要原因：{reasons}。"
        + f"碎屑面积{_render_number(attribution.sliver_area_km2, rounding)} km²，"
        + f"残差{_render_number(attribution.residual_km2, rounding)} km²；{closure}。"
    )


def _check_conclusion(text: str, evidence: NumericEvidence) -> CheckResult:
    checked = NumericChecker().check(text, evidence)
    if checked.violations:
        raise ValueError("Answer contains numbers without result evidence")
    return checked


def answer_coverage_comparison(
    query: SemanticQuery, context: QueryContext
) -> CoverageAnswer:
    resolution = context.registry.resolve_meaning(query.term, query.stage)
    if isinstance(resolution, ClarifyRequired) and query.selected_meaning_iri is None:
        return CoverageAnswer(
            needs_clarification=True,
            clarification_card=resolution,
        )

    result = execute_metric_query(query, context)
    comparison = result.comparison
    if result.previous_snapshot is None or comparison is None:
        raise ValueError("Selected meaning is not a coverage comparison")

    snapshot = result.snapshot
    reconcile_four_values(
        snapshot.comm_area_km2,
        snapshot.pub_area_km2,
        snapshot.overlap_area_km2,
        snapshot.total_area_km2,
    )
    attribution = _attribute(query, context, result)
    evidence = _numeric_evidence(result, attribution, context.spec.rounding)
    checked = _check_conclusion(
        _render_conclusion(result, attribution, context.spec.rounding), evidence
    )
    return CoverageAnswer(
        conclusion=checked.text,
        as_of=snapshot.as_of,
        spec_version=context.spec.version,
        geometry_version=snapshot.geometry_version,
        comm_area_km2=snapshot.comm_area_km2,
        pub_area_km2=snapshot.pub_area_km2,
        total_area_km2=snapshot.total_area_km2,
        overlap_area_km2=snapshot.overlap_area_km2,
        comparison_form=comparison.form,
        reason_buckets=() if attribution is None else tuple(attribution.buckets),
        residual_km2=None if attribution is None else attribution.residual_km2,
        sliver_area_km2=(
            None if attribution is None else attribution.sliver_area_km2
        ),
        evidence_ids=() if attribution is None else tuple(attribution.evidence_ids),
        numeric_violations=checked.violations,
        numeric_evidence=evidence,
    )
