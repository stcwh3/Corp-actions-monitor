# corp-actions-monitor

**Flags corporate actions before they hit the book.** Every run pulls splits, dividends, mergers
and spin-offs for a watchlist plus every position held in an Alpaca paper account, stores them in
SQL, and lists what is coming: the ex-date, when price or share count adjusts, and the pay date,
when cash or new shares arrive.

Corporate actions are a common source of reconciliation breaks: the broker shows 130 shares when
the internal book expects 13. This tool makes those changes expected instead of discovered.

Companion project to [tradeops](https://github.com/stcwh3/tradeops), a trading-operations stack.

## Status (as of 2026-12-11)

| Area | State |
|---|---|
| Fetch and store corporate actions in SQL | **Done**, covered by tests |
| Watchlist plus open paper positions | **Done** |
| List by ex-date or pay date | **Done** |
| Expected position and cash changes per event | **Done**, covered by tests |
| Live split test: BLNK 1-for-30 (ex-date 2026-12-11) | Prediction recorded 2026-12-10; result due 2026-12-14 |
| Daily pre-open report | Planned |
| Feed expected changes into tradeops reconciliation | **Done**: tradeops' `recon.py` reads `expected_changes` to explain breaks |

Incidents so far: **1**, resolved. See [INCIDENTS.md](INCIDENTS.md).
Predictions are checked against real outcomes in [VALIDATION.md](VALIDATION.md): 2 passed, 2 in progress.

## Example output

```
ex/effective  pay date    symbol  type             detail
2026-11-19    2026-12-10  MSFT    cash_dividend    $0.98/share
2026-11-20    2026-12-14  DIA     cash_dividend    $0.54628/share
2026-12-02    2026-12-23  NVDA    cash_dividend    $0.25/share
2026-12-07    2026-12-14  GOOGL   cash_dividend    $0.22/share
```

Held positions are marked `<-- HELD`, and each one gets an expected change, for example:

```
Expected changes to your positions:
  NVDA: 13 -> 130 shares, prices x0.1 on 2024-06-10
  MSFT: $14.70 cash on 2026-12-10 (price adjusts by about $0.98 on ex-date 2026-11-19)
```

## How a run works

```mermaid
flowchart LR
    W[Watchlist] --> S[Symbols to check]
    P[Open paper positions<br/>Alpaca trading API] --> S
    S --> F[Fetch corporate actions<br/>Alpaca data API]
    F --> N[Normalize each type<br/>keep raw JSON]
    N --> D[(SQLite)]
    F -->|status, counts| L[fetch_runs log]
    D --> O[List actions with ex-date<br/>or pay date in window]
```

## Design decisions

- **Two dates, two events.** The ex-date is when price or share count adjusts; the pay date is when
  cash or shares arrive. Both are listed, because an operations desk has to expect both (see INC-1).
- **The raw record is always stored.** Each action is mapped into common columns and its original
  JSON is kept, so a field the mapping misses is never lost.
- **Re-runs are safe.** Actions are keyed by Alpaca's id; fetching the same window twice adds nothing.
- **Every fetch is logged** in `fetch_runs` with its status and counts, so a failed or empty pull is
  visible rather than silent.
- **Never guess.** Action types without an automatic rule are stored as `needs_review` instead of
  getting a made-up adjustment.
- **Expected changes are stored, not just printed,** in `expected_changes`, so reconciliation can
  compare broker positions against them.
- **Plain HTTP, not the SDK.** Every field the API returns is visible and testable.
- **Tested against real data.** The split test uses the actual record Alpaca returns for NVDA's
  10-for-1 split in June 2024.

## Known gaps

- **Timeliness of upcoming events is unproven.** As of 2026-12-09 the source did not yet list
  December dividends for SPY, QQQ or TLT, which normally pay in December. Being monitored to see
  whether they appear before their ex-dates; if not, an announcements feed will be added.
- No warning yet when actions are fetched but none are displayed (INC-1 follow-up).

## Quick start (macOS, Python 3.9+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip3 install -r requirements.txt

python3 test_monitor.py            # 13 offline tests, no keys needed

cp .env.example .env               # Alpaca PAPER keys
python3 monitor.py                 # watchlist + open positions, next 30 days
python3 monitor.py --symbols NVDA --start 2024-06-01 --end 2024-06-15   # NVDA's 10-for-1 split
python3 monitor.py --raw --symbols NVDA --start 2024-06-01 --end 2024-06-15   # raw API response
```

## Layout

| File | Purpose |
|---|---|
| `monitor.py` | Entry point: builds the symbol list, fetches, stores and lists actions |
| `client.py` | Alpaca corporate actions and positions endpoints, with pagination |
| `normalize.py` | Maps each action type to common columns, keeping the raw record |
| `db.py`, `schema.sql` | SQLite: `corporate_actions` and the `fetch_runs` log |
| `impact.py` | Expected share, cash and price changes per action type; unknown types flagged for review |
| `test_monitor.py` | Normalization, idempotency, failure logging, the date-window regression and impact rules |
| `INCIDENTS.md` | Postmortems |
| `VALIDATION.md` | Predictions vs actual outcomes |

## Roadmap

- [x] Fetch, normalize and store corporate actions
- [x] Include open paper positions automatically
- [x] List by ex-date or pay date
- [x] Expected share, price and cash changes for each held position
- [ ] Daily pre-open report
- [x] Validate against NVDA's 2024 split
- [ ] Validate live: hold BLNK and GLTR through their splits
- [x] Feed expected changes into tradeops' nightly reconciliation
