from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal


_ARABIC_NUMBER_RE = re.compile(
    r"(?P<value>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"(?:\s*(?P<unit>平方公里|平方千米|km²|km2|平方米|m²|m2|公顷|ha|%|％))?",
    re.IGNORECASE,
)
_CHINESE_NUMERIC = (
    r"负?[零〇一二两三四五六七八九十百千万亿]+"
    r"(?:点[零〇一二两三四五六七八九]+)?"
)
_CHINESE_AREA_UNIT = r"平方公里|平方千米|km²|km2|平方米|m²|m2|公顷|ha|%|％"
_CHINESE_PERCENT_RE = re.compile(
    rf"百分之\s*(?P<value>{_CHINESE_NUMERIC})",
    re.IGNORECASE,
)
_CHINESE_UNIT_NUMBER_RE = re.compile(
    rf"(?P<value>{_CHINESE_NUMERIC})\s*(?P<unit>{_CHINESE_AREA_UNIT})",
    re.IGNORECASE,
)
_OPENING_BOUNDARY_CHARS = " \t\r\n，。！？!?；;,.：:（(【[《<「『〔〖{“‘\"'"
_TERMINAL_BOUNDARY_CHARS = " \t\r\n，。！？!?；;,.：:）)】]》>」』〕〗}”’\"'"
_CHINESE_CONTEXT_NUMBER_RE = re.compile(
    rf"(?P<prefix>合计|共计|达到|超过|大于|小于|为|是|有|约)\s*"
    rf"(?P<value>{_CHINESE_NUMERIC})"
    rf"(?P<suffix>明显不合理|不合理|不正确|不准确|不可靠|偏高|偏低|过高|过低|过大|过小)?"
    rf"(?=$|[{re.escape(_TERMINAL_BOUNDARY_CHARS)}])"
)
_CHINESE_STANDALONE_NUMBER_RE = re.compile(
    rf"(?:^|(?<=[{re.escape(_OPENING_BOUNDARY_CHARS)}]))"
    rf"(?P<value>{_CHINESE_NUMERIC})"
    rf"(?P<suffix>明显不合理|不合理|不正确|不准确|不可靠|偏高|偏低|过高|过低|过大|过小)?"
    rf"(?=$|[{re.escape(_TERMINAL_BOUNDARY_CHARS)}])"
)
_SENTENCE_RE = re.compile(
    r"[^。！？!?；;\n]+?(?:[。！？!?；;]+[ \t]*|\.(?=\s|$)[ \t]*|\n+|$)"
)
_AREA_UNIT_TO_KM2 = {
    "km2": Decimal("1"),
    "平方公里": Decimal("1"),
    "平方千米": Decimal("1"),
    "m2": Decimal("0.000001"),
    "平方米": Decimal("0.000001"),
    "ha": Decimal("0.01"),
    "公顷": Decimal("0.01"),
}
_UNIT_ALIASES = {
    "平方公里": "km2",
    "平方千米": "km2",
    "平方米": "m2",
    "公顷": "ha",
}
_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CHINESE_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
_CHINESE_GROUP_UNITS = {"万": 10000, "亿": 100000000}


def _parse_chinese_number(text: str) -> Decimal:
    negative = text.startswith("负")
    if negative:
        text = text[1:]
    integer_text, separator, fraction_text = text.partition("点")
    total = 0
    section = 0
    digit = 0
    for character in integer_text:
        if character in _CHINESE_DIGITS:
            digit = _CHINESE_DIGITS[character]
        elif character in _CHINESE_SMALL_UNITS:
            section += (digit or 1) * _CHINESE_SMALL_UNITS[character]
            digit = 0
        else:
            section += digit
            total += section * _CHINESE_GROUP_UNITS[character]
            section = 0
            digit = 0
    value = Decimal(total + section + digit)
    if separator:
        fraction = "".join(str(_CHINESE_DIGITS[item]) for item in fraction_text)
        value += Decimal(f"0.{fraction}")
    return -value if negative else value


def _as_decimal(value) -> Decimal:
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Evidence values must be numeric") from exc
    if not number.is_finite():
        raise ValueError("Evidence values must be finite")
    return number


def _normalize_unit(unit: str | None) -> str:
    normalized = (unit or "").lower().replace("²", "2").replace("％", "%")
    return _UNIT_ALIASES.get(normalized, normalized)


@dataclass(frozen=True)
class DerivedValue:
    value: Decimal
    rule: Literal["ratio", "difference", "percent", "round", "unit_conversion"]
    sources: tuple[Decimal, ...]
    unit: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _as_decimal(self.value))
        object.__setattr__(
            self,
            "sources",
            tuple(_as_decimal(source) for source in self.sources),
        )
        if self.unit is not None:
            object.__setattr__(self, "unit", _normalize_unit(self.unit))


@dataclass(frozen=True)
class NumericEvidence:
    values: tuple[Decimal, ...]
    round_precision: int | None = None
    derived: tuple[DerivedValue, ...] = ()
    percent_values: tuple[Decimal, ...] = ()

    def __post_init__(self) -> None:
        if self.round_precision is not None and (
            isinstance(self.round_precision, bool)
            or not isinstance(self.round_precision, int)
            or self.round_precision < 0
        ):
            raise ValueError("round_precision must be a non-negative integer")
        object.__setattr__(
            self,
            "values",
            tuple(_as_decimal(value) for value in self.values),
        )
        derived = tuple(self.derived)
        for item in derived:
            if not isinstance(item, DerivedValue):
                raise ValueError("derived entries must be DerivedValue instances")
            self._validate_derived(item)
        object.__setattr__(self, "derived", derived)
        object.__setattr__(
            self,
            "percent_values",
            tuple(_as_decimal(value) for value in self.percent_values),
        )

    def _validate_derived(self, derived: DerivedValue) -> None:
        if any(source not in self.values for source in derived.sources):
            raise ValueError("DerivedValue sources must come from result evidence")

        expected_arity = 1 if derived.rule in {"round", "unit_conversion"} else 2
        if derived.rule not in {
            "ratio",
            "difference",
            "percent",
            "round",
            "unit_conversion",
        }:
            raise ValueError(f"Unsupported derivation rule: {derived.rule}")
        if len(derived.sources) != expected_arity:
            raise ValueError(f"{derived.rule} requires {expected_arity} sources")
        if derived.rule == "unit_conversion":
            if derived.unit not in _AREA_UNIT_TO_KM2:
                raise ValueError("unit_conversion requires a bound target area unit")
        elif derived.unit is not None:
            raise ValueError("unit is only valid for unit_conversion")

        left = derived.sources[0]
        if derived.rule == "difference":
            expected = left - derived.sources[1]
        elif derived.rule in {"ratio", "percent"}:
            denominator = derived.sources[1]
            if denominator == 0:
                raise ValueError(f"{derived.rule} denominator must be nonzero")
            expected = left / denominator
            if derived.rule == "percent":
                expected *= 100
        elif derived.rule == "round":
            if self.round_precision is None:
                raise ValueError("round requires declared round_precision")
            quantum = Decimal(1).scaleb(-self.round_precision)
            expected = left.quantize(quantum, rounding=ROUND_HALF_UP)
        else:
            conversion = _AREA_UNIT_TO_KM2[derived.unit]
            expected = left / conversion
        if derived.value != expected:
            raise ValueError(
                f"DerivedValue does not match {derived.rule} recomputation"
            )


@dataclass(frozen=True)
class NumericViolation:
    token: str
    value: Decimal
    sentence: str
    reason: str


@dataclass(frozen=True)
class CheckResult:
    text: str
    violations: tuple[NumericViolation, ...]


def _allowed_values(unit: str | None, evidence: NumericEvidence) -> list[Decimal]:
    normalized_unit = _normalize_unit(unit)
    if normalized_unit == "%":
        candidates = list(evidence.percent_values)
        candidates.extend(
            derived.value
            for derived in evidence.derived
            if derived.rule == "percent"
        )
        return candidates
    if normalized_unit == "":
        candidates = list(evidence.values)
        candidates.extend(
            derived.value
            for derived in evidence.derived
            if derived.rule == "ratio"
        )
        return candidates
    if normalized_unit not in _AREA_UNIT_TO_KM2:
        return []

    if normalized_unit == "km2":
        candidates = list(evidence.values)
        candidates.extend(
            derived.value
            for derived in evidence.derived
            if derived.rule in {"difference", "round"}
        )
        return candidates
    return [
        derived.value
        for derived in evidence.derived
        if derived.rule == "unit_conversion" and derived.unit == normalized_unit
    ]


class NumericChecker:
    def __init__(self, tolerance=Decimal("0.000001")) -> None:
        self._tolerance = _as_decimal(tolerance)
        if self._tolerance < 0:
            raise ValueError("tolerance must be non-negative")

    def check(self, text: str, evidence: NumericEvidence) -> CheckResult:
        kept_sentences: list[str] = []
        violations: list[NumericViolation] = []
        for sentence in _SENTENCE_RE.findall(text):
            sentence_violations: list[NumericViolation] = []
            matches = [
                (match.start(), match, False)
                for match in _ARABIC_NUMBER_RE.finditer(sentence)
            ]
            matches.extend(
                (match.start(), match, "percent")
                for match in _CHINESE_PERCENT_RE.finditer(sentence)
            )
            matches.extend(
                (match.start(), match, "unit")
                for match in _CHINESE_UNIT_NUMBER_RE.finditer(sentence)
            )
            matches.extend(
                (match.start(), match, "context")
                for match in _CHINESE_CONTEXT_NUMBER_RE.finditer(sentence)
            )
            matches.extend(
                (match.start(), match, "context")
                for match in _CHINESE_STANDALONE_NUMBER_RE.finditer(sentence)
            )
            for _, match, chinese_context in sorted(matches, key=lambda item: item[0]):
                raw_value = match.group("value")
                value = (
                    _parse_chinese_number(raw_value)
                    if chinese_context
                    else Decimal(raw_value.replace(",", ""))
                )
                if chinese_context == "percent":
                    candidates = _allowed_values("%", evidence)
                elif chinese_context == "context":
                    candidates = _allowed_values(None, evidence)
                else:
                    candidates = _allowed_values(match.group("unit"), evidence)
                if not any(
                    abs(value - candidate) <= self._tolerance
                    for candidate in candidates
                ):
                    sentence_violations.append(
                        NumericViolation(
                            token=match.group(0),
                            value=value,
                            sentence=sentence,
                            reason="number is not present in the result evidence",
                        )
                    )
            if sentence_violations:
                violations.extend(sentence_violations)
            else:
                kept_sentences.append(sentence)
        return CheckResult(
            text="".join(kept_sentences),
            violations=tuple(violations),
        )
