"""Route clarified semantic IRIs to approved deterministic metric operations."""

from onto_query.attribution.compare import compare_snapshots
from onto_query.semantic.query import MetricResult, QueryContext, SemanticQuery
from onto_query.semantic.registry import ClarifyRequired, Meaning, UnknownTerm
from onto_query.spatial.coverage import materialize_coverage


def _selected_meaning(query: SemanticQuery, context: QueryContext) -> Meaning:
    resolution = context.registry.resolve_meaning(query.term, query.stage)
    if isinstance(resolution, UnknownTerm):
        raise ValueError("Unknown semantic term")
    if query.selected_meaning_iri is None:
        raise ValueError("Query requires explicit disambiguation")
    if isinstance(resolution, ClarifyRequired):
        selected = next(
            (
                candidate
                for candidate in resolution.candidates
                if candidate.iri == query.selected_meaning_iri
            ),
            None,
        )
        if selected is None:
            raise ValueError("Selected meaning IRI is not a clarification candidate")
        return selected
    if query.selected_meaning_iri != resolution.iri:
        raise ValueError("Selected meaning IRI does not match the resolved term")
    return resolution


def execute_metric_query(query: SemanticQuery, context: QueryContext) -> MetricResult:
    meaning = _selected_meaning(query, context)
    if meaning.binding is None:
        raise ValueError("Meaning has no approved metric binding")
    if context.spec.area_method != "geography":
        raise NotImplementedError(
            "area_method='albers' is not executable until projection/SRID parameters are defined"
        )
    if meaning.binding.operation == "materialize_coverage":
        snapshot = materialize_coverage(context.conn, context.spec, query.as_of)
        return MetricResult(meaning_iri=meaning.iri, snapshot=snapshot)
    if meaning.binding.operation == "compare_snapshots":
        if query.previous_as_of is None:
            raise ValueError("Coverage comparison requires previous_as_of")
        previous_spec = (
            context.previous_spec
            if context.previous_spec is not None
            else context.spec
        )
        previous = materialize_coverage(
            context.conn, previous_spec, query.previous_as_of
        )
        current = materialize_coverage(context.conn, context.spec, query.as_of)
        comparison = compare_snapshots(
            previous, current, context.spec, conn=context.conn
        )
        return MetricResult(
            meaning_iri=meaning.iri,
            snapshot=current,
            previous_snapshot=previous,
            comparison=comparison,
        )
    raise NotImplementedError("Metric operation is not implemented")
