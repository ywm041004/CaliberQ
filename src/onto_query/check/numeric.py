from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


_ARABIC_NUMBER_RE = re.compile(
    r"(?P<value>[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"(?:\s*(?P<unit>平方公里|平方千米|km²|km2|平方米|m²|m2|公顷|ha|%|％))?",
    re.IGNORECASE,
)
_CHINESE_NUMBER_RE = re.compile(
    r"(?P<value>负?[零〇一二两三四五六七八九十百千万亿]+"
    r"(?:点[零〇一二两三四五六七八九]+)?)"
    r"\s*(?P<unit>平方公里|平方千米|km²|km2|平方米|m²|m2|公顷|ha|%|％)",
    re.IGNORECASE,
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


@dataclass(frozen=True)
class NumericEvidence:
    values: tuple[Decimal, ...]
    round_precision: int | None = None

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


def _with_declared_rounding(
    candidates: list[Decimal], evidence: NumericEvidence
) -> list[Decimal]:
    if evidence.round_precision is None:
        return candidates
    quantum = Decimal(1).scaleb(-evidence.round_precision)
    return candidates + [
        candidate.quantize(quantum, rounding=ROUND_HALF_UP)
        for candidate in candidates
    ]


def _allowed_values(unit: str | None, evidence: NumericEvidence) -> list[Decimal]:
    normalized_unit = (unit or "").lower().replace("²", "2").replace("％", "%")
    if normalized_unit == "%":
        percentages = [
            numerator / denominator * 100
            for numerator in evidence.values
            for denominator in evidence.values
            if denominator != 0
        ]
        return _with_declared_rounding(percentages, evidence)
    if normalized_unit == "":
        candidates = list(evidence.values)
        candidates.extend(
            left - right for left in evidence.values for right in evidence.values
        )
        candidates.extend(
            numerator / denominator
            for numerator in evidence.values
            for denominator in evidence.values
            if denominator != 0
        )
        return _with_declared_rounding(candidates, evidence)
    if normalized_unit not in _AREA_UNIT_TO_KM2:
        return []

    candidates = list(evidence.values)
    candidates.extend(
        left - right for left in evidence.values for right in evidence.values
    )
    conversion = _AREA_UNIT_TO_KM2[normalized_unit]
    converted = [candidate / conversion for candidate in candidates]
    return _with_declared_rounding(converted, evidence)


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
                (match.start(), match, True)
                for match in _CHINESE_NUMBER_RE.finditer(sentence)
            )
            for _, match, is_chinese in sorted(matches, key=lambda item: item[0]):
                raw_value = match.group("value")
                value = (
                    _parse_chinese_number(raw_value)
                    if is_chinese
                    else Decimal(raw_value.replace(",", ""))
                )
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
