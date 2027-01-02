"""Versioned business semantics loaded from the semantic model, not hardcoded."""
from pathlib import Path

from pydantic import BaseModel, Field
import yaml


class SemanticRule(BaseModel):
    key: str
    title: str
    definition: str
    sql_expression: str | None = None
    sql_true: str | None = None
    sql_false: str | None = None
    applies_to: str


class BusinessSemantics(BaseModel):
    version: str
    name: str
    title: str
    description: str
    rules: list[SemanticRule]

    def by_key(self, key: str) -> SemanticRule:
        for rule in self.rules:
            if rule.key == key:
                return rule
        raise KeyError(f"Semantic rule not found: {key}")

    def as_dict(self) -> dict[str, str]:
        return {rule.key: rule.definition for rule in self.rules}


_MODEL_PATH = Path(__file__).resolve().with_name("business_semantics.yaml")


def load_business_semantics(path: Path | None = None) -> BusinessSemantics:
    payload = yaml.safe_load((path or _MODEL_PATH).read_text(encoding="utf-8"))
    return BusinessSemantics.model_validate(payload)
