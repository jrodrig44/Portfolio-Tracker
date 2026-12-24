"""Independent cost-basis reconstruction from documented acquisition lots.

Pure arithmetic over supplied lot records (shares and a unit cost or total
basis).  It never reads stored holdings, never assumes FIFO or an average, and
never invents a cost for a lot that has none: such lots are reported as
unpriced and make the result incomplete.  Comparing the result with a stored
amount reports the difference; it never overwrites either side.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Any, Iterable

ZERO = Decimal("0")
CENT = Decimal("0.01")
TOLERANCE = Decimal("0.005")


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        parsed = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return parsed if parsed.is_finite() else None


def reconstruct_basis(lots: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Sum documented lot costs.  A lot needs ``shares`` plus ``total_basis`` or ``unit_cost``."""
    total_shares = total_basis = unpriced_shares = ZERO
    priced = unpriced = 0
    by_account: dict[str, dict[str, Decimal]] = {}
    for lot in lots:
        shares = _decimal(lot.get("shares"))
        if shares is None or shares <= 0:
            continue
        account = str(lot.get("account") or "Unspecified")
        bucket = by_account.setdefault(account, {"shares": ZERO, "basis": ZERO})
        total_basis_value = _decimal(lot.get("total_basis"))
        unit = _decimal(lot.get("unit_cost"))
        cost = total_basis_value if total_basis_value is not None else (shares * unit if unit is not None else None)
        total_shares += shares
        bucket["shares"] += shares
        if cost is None:
            unpriced += 1
            unpriced_shares += shares
            continue
        priced += 1
        total_basis += cost
        bucket["basis"] += cost
    quantize = lambda value: value.quantize(CENT, rounding=ROUND_HALF_UP)  # noqa: E731
    return {
        "shares": total_shares, "basis": quantize(total_basis), "lot_count": priced + unpriced,
        "priced_lots": priced, "unpriced_lots": unpriced, "unpriced_shares": unpriced_shares,
        "complete": unpriced == 0 and priced > 0,
        "by_account": {a: {"shares": v["shares"], "basis": quantize(v["basis"])} for a, v in by_account.items()},
    }


def compare_basis(reconstructed: Any, stored: Any) -> dict[str, Any]:
    """Report (never resolve) the difference between a reconstructed and a stored basis."""
    rebuilt, kept = _decimal(reconstructed), _decimal(stored)
    if rebuilt is None or kept is None:
        return {"difference": None, "status": "UNAVAILABLE"}
    difference = (kept - rebuilt).quantize(CENT, rounding=ROUND_HALF_UP)
    if abs(difference) <= TOLERANCE:
        status = "MATCH"
    else:
        status = "STORED_EXCEEDS_RECONSTRUCTED" if difference > 0 else "RECONSTRUCTED_EXCEEDS_STORED"
    return {"difference": difference, "status": status, "reconstructed": rebuilt, "stored": kept}


__all__ = ["compare_basis", "reconstruct_basis"]
