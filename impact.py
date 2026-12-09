"""Expected effect of a corporate action on a held position.

Each rule answers: after this event, how many shares should the broker show, in which symbol,
how much cash should arrive, and how should old prices be adjusted to compare with new ones?
These expectations are what reconciliation checks against, so a split shows up as "expected"
instead of as a break.

Assumption: the position held now is the position held on the ex/record date.
"""
from __future__ import annotations

import json
import math


def _f(rec: dict, key: str):
    v = rec.get(key)
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def compute(action: dict, qty: float) -> dict:
    """action: a corporate_actions row (dict). qty: shares held. Returns an expected_changes row."""
    kind = action["action_type"]
    raw = json.loads(action["raw_json"])
    out = {
        "action_id": action["id"], "symbol": action["symbol"], "action_type": kind,
        "event_date": action.get("effective_date"), "qty_before": qty, "qty_after": None,
        "new_symbol": None, "new_symbol_qty": None, "cash": None, "price_factor": None,
        "needs_review": 0, "note": None,
    }

    if kind in ("forward_split", "reverse_split", "unit_split"):
        old, new = _f(raw, "old_rate"), _f(raw, "new_rate")
        if not old or not new:
            return _review(out, "split without both rates")
        exact = qty * new / old
        whole = math.floor(exact + 1e-9)
        out.update(qty_after=whole, price_factor=old / new)
        if exact - whole > 1e-9:
            out["note"] = f"{exact - whole:.4f} fractional share expected to be paid as cash in lieu"
        return out

    if kind == "cash_dividend":
        rate = _f(raw, "rate")
        if rate is None:
            return _review(out, "dividend without a rate")
        out.update(cash=round(qty * rate, 2), event_date=action.get("payable_date") or out["event_date"])
        out["note"] = f"price adjusts by about ${rate:g} on ex-date {action.get('effective_date')}"
        return out

    if kind == "cash_merger":
        rate = _f(raw, "rate")
        if rate is None:
            return _review(out, "cash merger without a rate")
        out.update(qty_after=0, cash=round(qty * rate, 2))
        return out

    if kind == "stock_merger":
        acq_rate, tgt_rate = _f(raw, "acquirer_rate"), _f(raw, "acquiree_rate")
        if not acq_rate or not tgt_rate:
            return _review(out, "stock merger without both rates")
        out.update(qty_after=0, new_symbol=raw.get("acquirer_symbol"),
                   new_symbol_qty=math.floor(qty * acq_rate / tgt_rate + 1e-9))
        return out

    if kind == "spin_off":
        src_rate, new_rate = _f(raw, "source_rate"), _f(raw, "new_rate")
        if not src_rate or not new_rate:
            return _review(out, "spin-off without both rates")
        out.update(new_symbol=raw.get("new_symbol"),
                   new_symbol_qty=math.floor(qty * new_rate / src_rate + 1e-9))
        out["note"] = "original position kept; its price drops by the spun-off value"
        return out

    if kind == "name_change":
        out.update(qty_after=0, new_symbol=raw.get("new_symbol"), new_symbol_qty=qty)
        return out

    return _review(out, f"no automatic rule for {kind}")


def _review(out: dict, why: str) -> dict:
    out.update(needs_review=1, note=why)
    return out


def describe(c: dict) -> str:
    """One readable line for the report."""
    s, q = c["symbol"], c["qty_before"]
    if c["needs_review"]:
        return f"{s}: REVIEW NEEDED ({c['note']})"
    parts = []
    if c["qty_after"] is not None:
        parts.append(f"{q:g} -> {c['qty_after']:g} shares")
    if c["new_symbol"]:
        parts.append(f"receive {c['new_symbol_qty']:g} {c['new_symbol']}")
    if c["cash"] is not None:
        parts.append(f"${c['cash']:,.2f} cash")
    if c["price_factor"] is not None:
        parts.append(f"prices x{c['price_factor']:g}")
    line = f"{s}: " + ", ".join(parts) + f" on {c['event_date']}"
    return line + (f" ({c['note']})" if c["note"] else "")
