"""Per-browser-session protection for active user interactions (v2.3.3).

Why this exists
---------------
Automatic and manual refreshes used to call ``area.clear()`` on the section that was on screen. Dialogs
were created inside the click handler's slot, i.e. *inside* that section, so every rebuild deleted the open
dialog (and any unsaved field values) on an ordinary market-price tick.

The fix is centralized here and in ``main.invalidate_sections``:

* An interaction (open dialog, dirty holdings grid, non-empty AI instructions, ...) is registered with
  :meth:`InteractionGuard.begin` and released with :meth:`InteractionGuard.end`.
* While a section is protected, ``invalidate_sections`` calls :meth:`InteractionGuard.defer` instead of
  clearing it. Repeated deferrals of the same section coalesce into one entry (the newest message wins).
* When the last protecting interaction ends, the pending sections are applied once.

The cached financial data (``holdings``, ``metrics``, ``history``) keeps updating while rendering is deferred.
One guard exists per page (browser session); nothing here is shared between sessions.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

GLOBAL_SCOPE = "*"


@dataclass(frozen=True)
class Interaction:
    token: int
    kind: str
    section: str  # a navigation area name, or GLOBAL_SCOPE


class InteractionGuard:
    """Registry of active interactions and the coalesced refreshes deferred behind them."""

    def __init__(self) -> None:
        self._active: dict[int, Interaction] = {}
        self._pending: dict[str, str] = {}
        self._next = 1
        self.deferred_count = 0  # individual deferral requests, before coalescing
        self.applied_batches = 0

    # -- interactions --------------------------------------------------------------------------
    def begin(self, kind: str, section: str | None = None) -> int:
        token = self._next
        self._next += 1
        self._active[token] = Interaction(token, kind, section or GLOBAL_SCOPE)
        return token

    def end(self, token: int | None) -> bool:
        """Release ``token``. Returns True when it was active (idempotent)."""
        return token is not None and self._active.pop(token, None) is not None

    @property
    def active(self) -> tuple[Interaction, ...]:
        return tuple(self._active.values())

    def is_active(self, token: int | None) -> bool:
        return token in self._active

    def protects(self, section: str) -> bool:
        return any(item.section in (GLOBAL_SCOPE, section) for item in self._active.values())

    # -- deferred refreshes ---------------------------------------------------------------------
    def defer(self, section: str, message: str) -> None:
        self.deferred_count += 1
        self._pending.pop(section, None)
        self._pending[section] = message

    def discard(self, sections: Iterable[str]) -> None:
        """Drop pending entries that are about to be rendered by a direct, unprotected invalidation."""
        for section in sections:
            self._pending.pop(section, None)

    @property
    def pending(self) -> dict[str, str]:
        return dict(self._pending)

    def release_ready(self) -> dict[str, str]:
        """Remove and return pending sections that no active interaction protects any more."""
        ready = {name: message for name, message in self._pending.items() if not self.protects(name)}
        for name in ready:
            del self._pending[name]
        if ready:
            self.applied_batches += 1
        return ready


def group_by_message(pending: Mapping[str, str]) -> list[tuple[tuple[str, ...], str]]:
    """Group sections sharing a message so each distinct message is applied as one invalidation."""
    grouped: dict[str, list[str]] = {}
    for name, message in pending.items():
        grouped.setdefault(message, []).append(name)
    return [(tuple(names), message) for message, names in grouped.items()]


# ---------------------------------------------------------------------------------------------------
# Material-change detection for financial entry. Ordinary market prices are deliberately NOT compared.
# ---------------------------------------------------------------------------------------------------

def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _same(left: Any, right: Any) -> bool:
    a, b = _decimal(left), _decimal(right)
    if a is None or b is None:
        return a is b
    return abs(a - b) <= Decimal("0.000000001")


def _plain(value: Any) -> str:
    parsed = _decimal(value)
    return "N/A" if parsed is None else format(parsed.normalize(), "f")


def holding_snapshot(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The accounting facts a sale depends on (shares and cost), never price or yield."""
    if row is None:
        return None
    cost = row.get("cost_basis") if row.get("cost_basis") not in (None, "") else row.get("amount_invested")
    return {"shares": row.get("shares"), "cost": cost}


def holding_changes(baseline: Mapping[str, Any] | None, current: Mapping[str, Any] | None) -> list[str]:
    """Plain-language material differences; empty when only market data moved."""
    if baseline is None:
        return []
    if current is None:
        return ["This holding is no longer available in the portfolio."]
    changes: list[str] = []
    if not _same(baseline.get("shares"), current.get("shares")):
        changes.append(f"Shares owned changed from {_plain(baseline.get('shares'))} to {_plain(current.get('shares'))}.")
    if not _same(baseline.get("cost"), current.get("cost")):
        changes.append(f"Amount invested changed from {_plain(baseline.get('cost'))} to {_plain(current.get('cost'))}.")
    return changes


def available_shares_changed(baseline: Any, current: Any) -> str | None:
    """Explain a difference between the HD shares shown to the user and those available now."""
    if baseline is None or current is None or _same(baseline, current):
        return None
    return f"Available HD shares in the selected account changed from {_plain(baseline)} to {_plain(current)}."
