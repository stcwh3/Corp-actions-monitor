"""Turn Alpaca's per-type records into one common row shape.

Field names differ by action type, so each record is mapped defensively with .get().
The full original record is always kept in raw_json, so an unmapped field is never lost.
"""
from __future__ import annotations

import json


def _num(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def normalize(kind: str, rec: dict) -> dict:
    # Response keys are plural ("forward_splits"); store the singular form ("forward_split").
    action_type = kind[:-1] if kind.endswith("s") else kind

    symbol = (
        rec.get("symbol")
        or rec.get("acquiree_symbol")
        or rec.get("source_symbol")
        or rec.get("old_symbol")
        or ""
    )
    effective = rec.get("ex_date") or rec.get("effective_date") or rec.get("process_date")

    return {
        "id": str(rec.get("id") or f"{action_type}:{symbol}:{effective}"),
        "action_type": action_type,
        "symbol": symbol,
        "effective_date": effective,
        "process_date": rec.get("process_date"),
        "record_date": rec.get("record_date"),
        "payable_date": rec.get("payable_date"),
        "old_rate": _num(rec.get("old_rate")),
        "new_rate": _num(rec.get("new_rate")),
        "cash_rate": _num(rec.get("rate")),
        "new_symbol": rec.get("acquirer_symbol") or rec.get("new_symbol"),
        "raw_json": json.dumps(rec, sort_keys=True),
    }
