# Validation log

How the monitor's predictions are checked against real outcomes. Each test states what the
monitor predicted before the event, what actually happened, and the verdict.

| # | Date | Test | Predicted | Actual | Verdict |
|---|---|---|---|---|---|
| V-1 | 2026-12-09 | NVDA 10-for-1 split (June 2024), replayed | 13 → 130 shares, prices × 0.1 on 2024-06-10 | 13 → 130 shares on 2024-06-10 | **Pass** |
| V-2 | 2026-12-09 | Market-wide scan against the live API | Returns position-changing actions | 51 actions: mostly reverse splits, plus forward splits, spin-offs, mergers, name changes | **Pass** |
| V-3 | Ex-date 2026-12-11 | BLNK 1-for-30 reverse split, live paper position | 45 → 1 share, prices × 30, 0.5 share as cash in lieu (recorded 2026-12-10 10:16 ET) | 2026-12-11 13:01 ET: price adjusted (× 30.3) but **quantity still 45**, showing a false $251.87 gain | **Prediction correct; broker break found.** Still unadjusted on 2026-12-15 |
| V-4 | Ex-date 2026-12-21 | GLTR 10-for-1 forward split, live paper position | 2 → 20 shares, prices × 0.1 | _pending_ | _pending_ |

---

## V-1: NVDA split replay

Ran the monitor over June 2024 with a simulated holding of 13 NVDA, using its own database so the
test could not touch production data:

```bash
CAM_DB=validation.db python3 monitor.py --symbols NVDA --start 2024-06-01 --end 2024-06-15 --held NVDA:13
```

The expected change matched the real outcome of NVDA's 10-for-1 split. The record Alpaca returned
for this split is also the fixture used in the unit tests.

## V-2: Market-wide scan

`python3 monitor.py --scan` requested every split, merger, spin-off, stock dividend and name change
in the next 30 days, with no symbol filter. It returned 51 actions, confirming the API supports
market-wide queries.

## V-3 and V-4: live split tests (in progress)

The replay proves the math. These tests check the whole loop on live data: hold a real paper
position through a split, record the prediction beforehand, then compare it with what the broker
shows afterwards.

| Stock | Event | Ex-date | Bought by | Shares | Why this name |
|---|---|---|---|---|---|
| BLNK | 1-for-30 reverse split | 2026-12-11 | 2026-12-10 | 45 | Tests a reverse split and the fractional-share case |
| GLTR | 10-for-1 forward split | 2026-12-21 | 2026-12-18 | 2 | Tests a forward split |

Both list on major exchanges, so Alpaca supports them; most other scan results were tiny or
over-the-counter names.

**V-3 prediction, recorded before the event.** 45 BLNK bought in the paper account on 2026-12-10.
The monitor picked the position up from the live account automatically and stored this row in
`expected_changes` at 2026-12-10 15:16:57 UTC (10:16 ET), the day before the ex-date:

```
BLNK: 45 -> 1 shares, prices x30 on 2026-12-11 (0.5000 fractional share expected to be paid as cash in lieu)
```

**V-3 result on the ex-date (2026-12-11, 13:01 ET).** The paper account showed:

| | Before the split | Ex-date, as shown by the broker | What it should be |
|---|---|---|---|
| Shares | 45 | **45** | 1 (plus 0.5 share paid as cash) |
| Price | $0.1928 (entry) | $5.84 | about $0.1928 × 30 = $5.78 |
| Unrealized P/L | | **+$251.87** | about +$0.09 (45 old shares are worth 1.5 new shares × $5.84 = $8.76, against $8.68 cost) |

The price moved by a factor of 30.3: the 1-for-30 split plus a small real move. The share count did
not change. The broker applied the split to the **price** but not yet to the **position**, so 45
pre-split shares were valued at the post-split price, inventing a gain of about $252.

This is the break the monitor exists to catch. Without the expected change on record, the false gain
would flow into the day's P&L as real. With it, the mismatch is explained before anyone acts on it:
the prediction (45 → 1 share, prices × 30) was right, and the broker's position was wrong.

**Follow-up, 2026-12-14 (one trading day after the ex-date).** The break persists. tradeops' new
post-trade risk check, run on the server at 09:54 ET, reported:

```
WARN unknown_position     BLNK (45 shares, $232.43) is outside the strategy universe
```

Still **45 shares**, now valued at $232.43 (about $5.17 a share, a post-split price). The paper
account had not adjusted the quantity over the weekend, so the false gain is still on the book. The
expected position remains 1 share plus cash for 0.5 share. Checked again daily until it adjusts or the
position is closed; how and when it resolves will be recorded here.

**2026-12-15:** still 45 shares, two trading days after the ex-date.

**Open questions these tests answer:**
- Does an Alpaca paper account adjust positions for splits at all?
- If it does, how is the fractional share handled (cash in lieu, rounding, or kept as a fraction)?

**Known limitation:** Alpaca paper accounts do not simulate dividends, so dividend predictions can't
be validated this way. Dividend payers are deliberately excluded from these tests.

**Side effect on tradeops:** these shares are bought by hand, so they are not in tradeops' order
history. Its reconciliation will see them as unexplained positions, a real case for it to handle.
