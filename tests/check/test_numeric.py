from decimal import Decimal

import pytest

from onto_query.check.numeric import DerivedValue, NumericChecker, NumericEvidence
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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("差值 30 km²。", Decimal("30")),
        ("比例 1.25。", Decimal("1.25")),
        ("百分比 125％。", Decimal("125")),
    ],
)
def test_numeric_checker_rejects_undeclared_operand_pairs(
    text: str, expected: Decimal
) -> None:
    result = NumericChecker().check(
        text,
        NumericEvidence(
            values=[Decimal("50"), Decimal("40"), Decimal("20"), Decimal("70")]
        ),
    )

    assert result.text == ""
    assert len(result.violations) == 1
    assert result.violations[0].value == expected


def test_numeric_checker_allows_ratio_difference_and_percent() -> None:
    text = "比例 1.25。差值 10 km²。百分之一百二十五。"
    evidence = NumericEvidence(
        values=[Decimal("50"), Decimal("40"), Decimal("20"), Decimal("70")],
        derived=[
            DerivedValue(
                value=Decimal("1.25"),
                rule="ratio",
                sources=[Decimal("50"), Decimal("40")],
            ),
            DerivedValue(
                value=Decimal("10"),
                rule="difference",
                sources=[Decimal("50"), Decimal("40")],
            ),
            DerivedValue(
                value=Decimal("125"),
                rule="percent",
                sources=[Decimal("50"), Decimal("40")],
            ),
        ],
    )

    result = NumericChecker().check(text, evidence)

    assert result.text == text
    assert result.violations == ()


def test_numeric_checker_allows_whitelisted_area_unit_conversions() -> None:
    text = "合计 70000000 m²。合计 7000 公顷。"
    evidence = NumericEvidence(
        values=[Decimal("70")],
        derived=[
            DerivedValue(
                value=Decimal("70000000"),
                rule="unit_conversion",
                sources=[Decimal("70")],
                unit="m²",
            ),
            DerivedValue(
                value=Decimal("7000"),
                rule="unit_conversion",
                sources=[Decimal("70")],
                unit="公顷",
            ),
        ],
    )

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
    evidence = NumericEvidence(
        values=[Decimal("70.126")],
        round_precision=1,
        derived=[
            DerivedValue(
                value=Decimal("70.1"),
                rule="round",
                sources=[Decimal("70.126")],
            )
        ],
    )

    result = NumericChecker().check(text, evidence)

    assert result.text == text
    assert result.violations == ()


def test_numeric_evidence_recomputes_declared_derivation() -> None:
    with pytest.raises(ValueError):
        NumericEvidence(
            values=[Decimal("50"), Decimal("40")],
            derived=[
                DerivedValue(
                    value=Decimal("11"),
                    rule="difference",
                    sources=[Decimal("50"), Decimal("40")],
                )
            ],
        )


def test_numeric_evidence_rejects_sources_outside_result_values() -> None:
    with pytest.raises(ValueError):
        NumericEvidence(
            values=[Decimal("50"), Decimal("40")],
            derived=[
                DerivedValue(
                    value=Decimal("30"),
                    rule="difference",
                    sources=[Decimal("50"), Decimal("20")],
                )
            ],
        )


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
        NumericEvidence(
            values=[Decimal("1")],
            derived=[
                DerivedValue(
                    value=Decimal("1e6"),
                    rule="unit_conversion",
                    sources=[Decimal("1")],
                    unit="m²",
                )
            ],
        ),
    )

    assert result.text == "合计 1e6 m²。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("1e9")


def test_numeric_checker_checks_unitless_chinese_numerals() -> None:
    result = NumericChecker().check(
        "合计七十。合计九百九十九。",
        NumericEvidence(values=[Decimal("70")]),
    )

    assert result.text == "合计七十。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("999")


def test_numeric_checker_checks_single_unitless_chinese_digit() -> None:
    result = NumericChecker().check(
        "合计七。合计八。",
        NumericEvidence(values=[Decimal("7")]),
    )

    assert result.text == "合计七。"
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("8")


def test_numeric_checker_checks_chinese_percent_phrasing() -> None:
    result = NumericChecker().check(
        "百分之一百二十五。",
        NumericEvidence(values=[Decimal("70")]),
    )

    assert result.text == ""
    assert len(result.violations) == 1
    assert result.violations[0].value == Decimal("125")


def test_numeric_checker_does_not_treat_common_chinese_words_as_numbers() -> None:
    text = "统一口径。"
    result = NumericChecker().check(text, NumericEvidence(values=[]))

    assert result.text == text
    assert result.violations == ()
