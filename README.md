# corp-actions-monitor

Flags upcoming corporate actions (splits, dividends, mergers, spin-offs) for a watchlist and
for the positions held in an Alpaca paper account, so position changes are expected before
the market opens instead of discovered as reconciliation breaks.

Companion project to [tradeops](https://github.com/stcwh3/tradeops).

## Status

| Area | State |
|---|---|
| Fetch and store corporate actions in SQL | **Done**, covered by tests |
| Watchlist plus open paper positions | **Done** |
| Expected position and price adjustments | Planned |
| Daily pre-open report | Planned |
| Validation against a historical split | Planned |
| Feed adjustments into tradeops reconciliation | Planned |

## Quick start (macOS, Python 3.9+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip3 install -r requirements.txt

python3 test_monitor.py            # offline tests, no keys needed

cp .env.example .env               # same Alpaca PAPER keys as tradeops
python3 monitor.py                 # watchlist + open positions, today -> 30 days out
python3 monitor.py --symbols NVDA --start 2024-06-01 --end 2024-06-15   # NVDA's 10-for-1 split
```

## Design decisions

- **Plain HTTP, not the SDK.** Every field the API returns is visible.
- **The raw record is always stored.** Each action is normalized into common columns, and the
  original JSON is kept too, so a field the mapping misses is never lost.
- **Re-runs are safe.** Actions are keyed by Alpaca's id; fetching the same window twice adds nothing.
- **Every fetch is logged** in `fetch_runs` with its status, so a failed or empty pull is visible.
