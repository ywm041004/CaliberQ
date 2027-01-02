from __future__ import annotations

from decimal import Decimal, InvalidOperation


def _as_decimal(value) -> Decimal:
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Reconciliation values must be numeric") from exc
    if not number.is_finite():
        raise ValueError("Reconciliation values must be finite")
    return number


def reconcile_four_values(
    comm,
    pub,
    overlap,
    total,
    tolerance=Decimal("0.000001"),
) -> None:
    comm_value = _as_decimal(comm)
    pub_value = _as_decimal(pub)
    overlap_value = _as_decimal(overlap)
    total_value = _as_decimal(total)
    tolerance_value = _as_decimal(tolerance)
    if tolerance_value < 0:
        raise ValueError("tolerance must be non-negative")

    residual = comm_value + pub_value - overlap_value - total_value
    if abs(residual) > tolerance_value:
        raise ValueError(
            "Four-value identity failed: comm + pub - overlap != total "
            f"(residual={residual})"
        )
