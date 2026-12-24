"""Local, network-free preflight shown before a paid comprehensive AI analysis.

Nothing here contacts a provider, retries, or invents values: it reports which Investor Profile fields are
missing, which recommendations/projections that makes unavailable, and which independent financial checks
already fail on the saved data, so the owner decides before credits are spent.
"""
from __future__ import annotations

from typing import Any, Mapping

from investor_profile import FIELDS

FIELD_LABELS = {
    "primary_goal": "Primary goal",
    "risk_tolerance": "Risk tolerance",
    "investment_horizon_years": "Investment horizon",
    "regular_biweekly_contribution": "Regular biweekly contribution",
    "espp_biweekly_contribution": "ESPP biweekly contribution",
    "espp_discount_pct": "ESPP discount",
    "employer_stock_ticker": "Employer stock ticker",
}
# What cannot be produced (never guessed) while each field is missing.
CONSEQUENCES = {
    "regular_biweekly_contribution": ["Exact biweekly allocation recommendation (dollar amounts and percentages)",
                                      "Funded 10-year and 20-year projections and income milestones"],
    "investment_horizon_years": ["Funded long-term projections for your own horizon"],
    "risk_tolerance": ["Risk-aligned allocation guidance"],
    "primary_goal": ["Goal-aligned recommendations"],
    "employer_stock_ticker": ["Future employer-stock exposure and ESPP separation"],
    "espp_biweekly_contribution": ["ESPP contributions kept separate from regular contributions"],
    "espp_discount_pct": ["ESPP discount benefit in projections"],
}


def profile_gaps(profile: Mapping[str, Any] | None) -> list[str]:
    profile = profile or {}
    return [f for f in FIELDS if profile.get(f) in (None, "")]


def profile_consequences(missing: list[str]) -> list[str]:
    seen: list[str] = []
    for field in missing:
        for text in CONSEQUENCES.get(field, []):
            if text not in seen:
                seen.append(text)
    return seen


REMEDIATION = {
    "transactions": "Review the Transactions page: confirm the sale quantity, price, fees, proceeds and remaining shares/cost. Correct a record only through its reversal/entry flow; nothing is changed automatically.",
    "holdings": "Review the Holdings page for the listed security (shares, price, cost, sector, asset type) and refresh market data.",
    "exposure": "Reload fund sector data (Refresh Data) and review the Analysis fund look-through status.",
    "health": "Review the Health page; its inputs disagree with the independent calculation.",
}
DEFAULT_REMEDIATION = "Review the affected records on the page named in the calculation id; nothing is changed automatically."


class FinancialPreflightError(Exception):
    """Material independent-validation failures: a paid request must not be sent."""

    def __init__(self, failures: list[dict[str, Any]]):
        super().__init__(f"{len(failures)} material financial calculation failure(s)")
        self.failures = failures


def validation_failures(validation: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Material = an independent calculation that disagrees with the application (status FAIL)."""
    return [f for f in (validation or {}).get("findings", []) if f.get("status") == "FAIL"]


def validation_limitations(validation: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """Nonblocking: documented warnings (for example an owner-provided basis difference) only."""
    return [f for f in (validation or {}).get("findings", []) if f.get("status") == "WARNING"]


def blocking_failures(validation: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    return validation_failures(validation)


def build_preflight(profile: Mapping[str, Any] | None, validation: Mapping[str, Any] | None = None) -> dict[str, Any]:
    missing = profile_gaps(profile)
    failures = validation_failures(validation)
    return {
        "missing_fields": missing,
        "missing_labels": [FIELD_LABELS[f] for f in missing],
        "unavailable": profile_consequences(missing),
        "failures": [{"id": f.get("validation_id"), "application": f.get("application_value"),
                      "expected": f.get("independently_calculated_value"), "explanation": f.get("explanation"),
                      "remediation": REMEDIATION.get(f.get("section"), DEFAULT_REMEDIATION)}
                     for f in failures],
        "limitations": [{"id": f.get("validation_id"), "explanation": f.get("explanation")} for f in validation_limitations(validation)],
        # A: optional profile gaps need an explicit Continue Anyway. B: warnings only inform. C: failures block.
        "blocked": bool(failures),
        "needs_confirmation": bool(missing) and not failures,
    }


def local_validation(holdings, metrics, history, portfolio_db_path, **options) -> dict[str, Any]:
    """Run the same independent validator on the saved data with no provider or network access."""
    from nicegui_app.services.integrated_ai import prepare_snapshot
    from portfolio_validation import validate_financials
    snapshot = prepare_snapshot(holdings, metrics, "Comprehensive Portfolio Review", "preflight", "",
                                apply_research=False, history=history, enhanced=True, portfolio_db_path=portfolio_db_path, **options)
    return validate_financials(snapshot.inputs, snapshot.payload)
