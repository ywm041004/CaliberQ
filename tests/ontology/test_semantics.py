from pathlib import Path

import pytest

from onto_query.ontology.semantics import BusinessSemantics, load_business_semantics


MODEL_PATH = (
    Path(__file__).resolve().parents[2]
    / "src/onto_query/ontology/business_semantics.yaml"
)


def test_load_business_semantics_from_yaml():
    semantics = load_business_semantics(MODEL_PATH)
    assert semantics.version == "1.0.0"
    assert semantics.name == "business-semantics"
    assert len(semantics.rules) == 3


def test_semantic_rules_have_sql_bindings():
    semantics = load_business_semantics(MODEL_PATH)
    cloud = semantics.by_key("cloud")
    assert cloud.sql_expression == "COALESCE(realcloud, cloud)"
    entity = semantics.by_key("entity")
    assert entity.sql_true == "entity NOT IN (0, 10)"
    assert entity.sql_false == "entity IN (0, 10)"
    geometry = semantics.by_key("geometry")
    assert geometry.sql_expression == "COALESCE(boundnocld, bound)"


def test_as_dict_returns_definitions_for_display():
    semantics = load_business_semantics(MODEL_PATH)
    definitions = semantics.as_dict()
    assert "realcloud" in definitions["cloud"]
    assert "0 或 10" in definitions["entity"]
    assert "boundnocld" in definitions["geometry"]


def test_unknown_rule_key_raises():
    semantics = load_business_semantics(MODEL_PATH)
    with pytest.raises(KeyError):
        semantics.by_key("nonexistent")
