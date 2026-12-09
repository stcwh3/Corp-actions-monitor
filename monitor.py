"""Corporate actions monitor: fetch, store and list corporate actions for a watchlist
plus whatever the paper account currently holds.

    python3 monitor.py                         # today -> 30 days ahead, watchlist + open positions
    python3 monitor.py --start 2024-06-01 --end 2024-06-15 --symbols NVDA   # backtest window
    python3 monitor.py --raw --symbols NVDA --start 2024-06-01 --end 2024-06-15  # print raw API response
    python3 monitor.py --scan                  # whole market: splits, mergers, spin-offs, name changes
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta

import client
import config
import db
import impact
from normalize import normalize

FETCH_BUFFER_DAYS = 60

# Market-wide scans skip cash dividends by default: there are thousands, and they rarely change a position.
SCAN_TYPES = ["forward_split", "reverse_split", "unit_split", "stock_dividend", "spin_off",
              "cash_merger", "stock_merger", "stock_and_cash_merger", "name_change"]


def collect_symbols(extra: list[str] | None, include_positions: bool,
                    override: dict[str, float] | None = None) -> tuple[list[str], dict[str, float]]:
    """Symbols to check, plus held quantities. `override` replaces live positions (for testing)."""
    held: dict[str, float] = {}
    if override is not None:
        held = dict(override)
    elif include_positions:
        held = {p["symbol"]: p["qty"] for p in client.fetch_positions()}
    symbols = sorted(set(extra or config.WATCHLIST) | set(held))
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


def window_actions(conn, start: str, end: str, symbols: list[str]):
    placeholders = ",".join("?" for _ in symbols)
    return conn.execute(
        f"""SELECT * FROM corporate_actions
            WHERE symbol IN ({placeholders})
              AND (effective_date BETWEEN ? AND ? OR payable_date BETWEEN ? AND ?)
            ORDER BY COALESCE(MIN(effective_date, payable_date), effective_date), symbol""",
        (*symbols, start, end, start, end),
    ).fetchall()


def expected_changes(conn, start: str, end: str, held: dict[str, float]) -> list[dict]:
    """Compute and store the expected effect of every in-window action on a held position."""
    if not held:
        return []
    changes = [impact.compute(dict(r), held[r["symbol"]])
               for r in window_actions(conn, start, end, sorted(held))]
    db.save_expected(conn, changes)
    return changes


def print_actions(conn, start: str, end: str, symbols: list[str], held: dict[str, float]) -> None:
    """List actions whose ex/effective date or pay date falls in [start, end].

    The ex-date is when shares or price adjust; the pay date is when cash or new shares arrive.
    Both are events an operations desk needs to expect.
    """
    rows = window_actions(conn, start, end, symbols)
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
    ap.add_argument("--scan", action="store_true",
                    help="scan the whole market for position-changing actions instead of the watchlist")
    ap.add_argument("--held", help="pretend positions, e.g. NVDA:13,SPY:5 (replaces live positions)")
    args = ap.parse_args()

    extra = [s.strip().upper() for s in args.symbols.split(",")] if args.symbols else None

    if args.raw:
        print(json.dumps(client.fetch_corporate_actions(extra or config.WATCHLIST, args.start, args.end), indent=2))
        return

    if args.scan:
        conn = db.connect(config.DB_PATH)
        fetch_end = (date.fromisoformat(args.end) + timedelta(days=FETCH_BUFFER_DAYS)).isoformat()
        raw = client.fetch_corporate_actions(None, args.start, fetch_end, SCAN_TYPES)
        rows = [normalize(kind, rec) for kind, recs in raw.items() for rec in recs]
        new = db.upsert_actions(conn, rows)
        db.log_run(conn, args.start, fetch_end, ["*scan*"], len(rows), new, "ok")
        found = sorted({r["symbol"] for r in rows if r["symbol"]})
        print(f"Market scan {args.start} to {args.end}: {len(rows)} position-changing actions, {new} new.\n")
        print_actions(conn, args.start, args.end, found or ["-"], {})
        return

    override = None
    if args.held:
        override = {k.strip().upper(): float(v) for k, v in (x.split(":") for x in args.held.split(","))}
    symbols, held = collect_symbols(extra, include_positions=not args.no_positions, override=override)
    conn = db.connect(config.DB_PATH)
    # Alpaca filters by process_date, which for dividends is the pay date and can be weeks
    # after the ex-date. Fetch further out, then filter on the dates that matter below.
    fetch_end = (date.fromisoformat(args.end) + timedelta(days=FETCH_BUFFER_DAYS)).isoformat()
    fetched, new = run(args.start, fetch_end, symbols, conn)
    print(f"Checked {len(symbols)} symbols from {args.start} to {args.end}: {fetched} actions, {new} new.\n")
    print_actions(conn, args.start, args.end, symbols, held)

    changes = expected_changes(conn, args.start, args.end, held)
    print("\nExpected changes to your positions:")
    if not changes:
        print("None in this window.")
    for c in changes:
        print("  " + impact.describe(c))


if __name__ == "__main__":
    main()
