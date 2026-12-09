"""Thin client for Alpaca's corporate actions and positions endpoints.

Uses plain HTTP (requests) rather than the SDK so every field in the response is visible
and nothing is hidden behind model classes.
"""
from __future__ import annotations

import requests

import config


def _headers() -> dict:
    if not (config.ALPACA_KEY and config.ALPACA_SECRET):
        raise RuntimeError("Missing ALPACA_API_KEY / ALPACA_API_SECRET (put your paper keys in .env)")
    return {"APCA-API-KEY-ID": config.ALPACA_KEY, "APCA-API-SECRET-KEY": config.ALPACA_SECRET}


def fetch_corporate_actions(symbols: list[str] | None, start: str, end: str,
                            types: list[str] | None = None) -> dict[str, list[dict]]:
    """Return {action_type_key: [records]} for all pages. Dates are YYYY-MM-DD, inclusive.

    symbols=None scans the whole market; types limits the action types (e.g. ["forward_split"]).
    """
    params = {"start": start, "end": end, "limit": 1000}
    if symbols:
        params["symbols"] = ",".join(symbols)
    if types:
        params["types"] = ",".join(types)
    merged: dict[str, list[dict]] = {}
    while True:
        resp = requests.get(config.DATA_URL, headers=_headers(), params=params, timeout=30)
        resp.raise_for_status()
        body = resp.json()
        for kind, records in (body.get("corporate_actions") or {}).items():
            merged.setdefault(kind, []).extend(records or [])
        token = body.get("next_page_token")
        if not token:
            return merged
        params["page_token"] = token


def fetch_positions() -> list[dict]:
    resp = requests.get(f"{config.PAPER_TRADING_URL}/v2/positions", headers=_headers(), timeout=30)
    resp.raise_for_status()
    return [{"symbol": p["symbol"], "qty": float(p["qty"])} for p in resp.json()]
