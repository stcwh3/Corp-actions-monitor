"""Corporate actions monitor: fetch, store and list corporate actions for a watchlist
plus whatever the paper account currently holds.

    python3 monitor.py                         # today -> 30 days ahead, watchlist + open positions
    python3 monitor.py --start 2024-06-01 --end 2024-06-15 --symbols NVDA   # backtest window
    python3 monitor.py --raw --symbols NVDA --start 2024-06-01 --end 2024-06-15  # print raw API response
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta

import client
import config
import db
from normalize import normalize

FETCH_BUFFER_DAYS = 60


def collect_symbols(extra: list[str] | None, include_positions: bool) -> tuple[list[str], set[str]]:
    held: set[str] = set()
    if include_positions:
        held = {p["symbol"] for p in client.fetch_positions()}
    symbols = sorted(set(extra or config.WATCHLIST) | held)
    return symbols, held


def run(start: str, end: str, symbols: list[str], conn) -> tuple[int, int]:
    try:
        raw = client.fetch_corporate_actions(symbols, start, end)
        rows = [normalize(kind, rec) for kind, recs in raw.items() for rec in recs]
        new = db.upsert_actions(conn, rows)
        db.log_run(conn, start, end, symbols, len(rows), new, "ok")
        return len(rows), new
    except Exception as exc:
        db.log_run(conn, start, end, symbols, 0, 0, "error", str(exc))
        raise


def print_actions(conn, start: str, end: str, symbols: list[str], held: set[str]) -> None:
    """List actions whose ex/effective date or pay date falls in [start, end].

    The ex-date is when shares or price adjust; the pay date is when cash or new shares arrive.
    Both are events an operations desk needs to expect.
    """
    placeholders = ",".join("?" for _ in symbols)
    rows = conn.execute(
        f"""SELECT action_type, symbol, effective_date, payable_date, old_rate, new_rate, cash_rate, new_symbol
            FROM corporate_actions
            WHERE symbol IN ({placeholders})
              AND (effective_date BETWEEN ? AND ? OR payable_date BETWEEN ? AND ?)
            ORDER BY COALESCE(MIN(effective_date, payable_date), effective_date), symbol""",
        (*symbols, start, end, start, end),
    ).fetchall()
    if not rows:
        print("No corporate actions found in this window.")
        return
    print(f"{'ex/effective':<13} {'pay date':<11} {'symbol':<7} {'type':<16} detail")
    for r in rows:
        if r["new_rate"] and r["old_rate"]:
            detail = f"{r['new_rate']:g}-for-{r['old_rate']:g}"
        elif r["cash_rate"] is not None:
            detail = f"${r['cash_rate']:g}/share"
        else:
            detail = r["new_symbol"] or ""
        flag = "  <-- HELD" if r["symbol"] in held else ""
        print(f"{r['effective_date'] or '?':<13} {r['payable_date'] or '-':<11} {r['symbol']:<7} "
              f"{r['action_type']:<16} {detail}{flag}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=date.today().isoformat())
    ap.add_argument("--end", default=(date.today() + timedelta(days=30)).isoformat())
    ap.add_argument("--symbols", help="comma-separated; defaults to the watchlist")
    ap.add_argument("--no-positions", action="store_true", help="skip reading open paper positions")
    ap.add_argument("--raw", action="store_true", help="print the raw API response and exit")
    args = ap.parse_args()

    extra = [s.strip().upper() for s in args.symbols.split(",")] if args.symbols else None

    if args.raw:
        print(json.dumps(client.fetch_corporate_actions(extra or config.WATCHLIST, args.start, args.end), indent=2))
        return

    symbols, held = collect_symbols(extra, include_positions=not args.no_positions)
    conn = db.connect(config.DB_PATH)
    # Alpaca filters by process_date, which for dividends is the pay date and can be weeks
    # after the ex-date. Fetch further out, then filter on the dates that matter below.
    fetch_end = (date.fromisoformat(args.end) + timedelta(days=FETCH_BUFFER_DAYS)).isoformat()
    fetched, new = run(args.start, fetch_end, symbols, conn)
    print(f"Checked {len(symbols)} symbols from {args.start} to {args.end}: {fetched} actions, {new} new.\n")
    print_actions(conn, args.start, args.end, symbols, held)


if __name__ == "__main__":
    main()
