from decimal import Decimal

import pytest

from onto_query.check.numeric import NumericChecker, NumericEvidence
from onto_query.check.reconcile import reconcile_four_values


def test_reconcile_four_values_subtracts_overlap() -> None:
    result = reconcile_four_values(
        Decimal("50"),
        Decimal("40"),
        Decimal("20"),
        Decimal("70"),
    )

    assert result is None


def test_reconcile_four_values_rejects_non_closure() -> None:
    with pytest.raises(ValueError):
        reconcile_four_values(
            Decimal("50"),
            Decimal("40"),
            Decimal("20"),
            Decimal("71"),
        )


def test_reconcile_four_values_does_not_assume_zero_overlap() -> None:
    with pytest.raises(ValueError):
        reconcile_four_values(
            Decimal("50"),
            Decimal("40"),
            Decimal("20"),
            Decimal("90"),
        )


def test_numeric_checker_flags_and_removes_unsourced_total() -> None:
    result = NumericChecker().check(
        "合计 70 km²。合计 999 km²。",
        NumericEvidence(values=[Decimal("70")]),
    )

    assert result.text == "合计 70 km²。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("999")


def test_numeric_checker_allows_ratio_difference_and_percent() -> None:
    text = "比例 1.25。差值 10 km²。百分比 125％。"
    evidence = NumericEvidence(
        values=[Decimal("50"), Decimal("40"), Decimal("20"), Decimal("70")]
    )

    result = NumericChecker().check(text, evidence)

    assert result.text == text
    assert result.violations == ()


def test_numeric_checker_allows_whitelisted_area_unit_conversions() -> None:
    text = "合计 70000000 m²。合计 7000 公顷。"
    evidence = NumericEvidence(values=[Decimal("70")])

    result = NumericChecker().check(text, evidence)

    assert result.text == text
    assert result.violations == ()


def test_numeric_checker_normalizes_chinese_numerals_before_checking() -> None:
    result = NumericChecker().check(
        "合计七十平方公里。合计九百九十九平方公里。",
        NumericEvidence(values=[Decimal("70")]),
    )

    assert result.text == "合计七十平方公里。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("999")


def test_numeric_checker_allows_rounding_at_declared_precision() -> None:
    text = "合计 70.1 km²。"
    evidence = NumericEvidence(values=[Decimal("70.126")], round_precision=1)

    result = NumericChecker().check(text, evidence)

    assert result.text == text
    assert result.violations == ()


def test_numeric_checker_removes_only_the_invalid_english_sentence() -> None:
    result = NumericChecker().check(
        "Total 999 km². Total 70 km².",
        NumericEvidence(values=[Decimal("70")]),
    )

    assert result.text == "Total 70 km²."
    assert len(result.violations) == 1


def test_numeric_checker_does_not_allow_unlisted_sum_derivation() -> None:
    result = NumericChecker().check(
        "合计 90 km²。",
        NumericEvidence(
            values=[Decimal("50"), Decimal("40"), Decimal("20"), Decimal("70")]
        ),
    )

    assert result.text == ""
    assert len(result.violations) == 1


def test_numeric_checker_parses_scientific_notation_as_one_number() -> None:
    result = NumericChecker().check(
        "合计 1e6 m²。合计 1e9 m²。",
        NumericEvidence(values=[Decimal("1")]),
    )

    assert result.text == "合计 1e6 m²。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("1e9")
