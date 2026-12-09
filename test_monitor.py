"""Offline tests: python3 test_monitor.py   (or python3 -m pytest -q). No network or keys needed."""
import os
import tempfile

import db
import monitor
from normalize import normalize

# Shaped like Alpaca's response: {action_type_plural: [records]}
FIXTURE = {
    "forward_splits": [
        # Real record returned by Alpaca for NVDA's 10-for-1 split (captured 2026-12-09).
        {"cusip": "67066G104", "due_bill_redemption_date": "2024-06-10", "ex_date": "2024-06-10",
         "id": "50199fac-0af8-43ef-9846-eaf64c6d322d", "new_rate": 10, "old_rate": 1,
         "payable_date": "2024-06-10", "process_date": "2024-06-10", "record_date": "2024-06-07",
         "symbol": "NVDA"},
    ],
    "cash_dividends": [
        {"id": "cd-1", "symbol": "SPY", "rate": 1.7, "process_date": "2024-06-21",
         "ex_date": "2024-06-21", "record_date": "2024-06-21", "payable_date": "2024-07-31"},
    ],
    "stock_mergers": [
        {"id": "sm-1", "acquirer_symbol": "NEWCO", "acquiree_symbol": "OLDCO",
         "acquirer_rate": 0.5, "acquiree_rate": 1, "effective_date": "2024-06-14"},
    ],
}


def fresh_db():
    return db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))


def test_split_is_normalized():
    r = normalize("forward_splits", FIXTURE["forward_splits"][0])
    assert r["action_type"] == "forward_split"
    assert (r["symbol"], r["effective_date"], r["old_rate"], r["new_rate"]) == ("NVDA", "2024-06-10", 1.0, 10.0)


def test_dividend_rate_maps_to_cash_rate():
    r = normalize("cash_dividends", FIXTURE["cash_dividends"][0])
    assert r["cash_rate"] == 1.7 and r["payable_date"] == "2024-07-31"


def test_merger_uses_acquiree_as_affected_symbol():
    r = normalize("stock_mergers", FIXTURE["stock_mergers"][0])
    assert (r["symbol"], r["new_symbol"], r["effective_date"]) == ("OLDCO", "NEWCO", "2024-06-14")


def test_raw_record_is_always_kept():
    r = normalize("forward_splits", {"id": "x", "symbol": "ABC", "surprise_field": 42})
    assert '"surprise_field": 42' in r["raw_json"]


def test_upsert_counts_only_new_and_is_idempotent():
    conn = fresh_db()
    rows = [normalize(k, rec) for k, recs in FIXTURE.items() for rec in recs]
    assert db.upsert_actions(conn, rows) == 3
    assert db.upsert_actions(conn, rows) == 0  # re-running the same fetch adds nothing
    assert conn.execute("SELECT COUNT(*) FROM corporate_actions").fetchone()[0] == 3


def test_run_logs_success_and_failure(monkeypatch=None):
    conn = fresh_db()
    original = monitor.client.fetch_corporate_actions
    try:
        monitor.client.fetch_corporate_actions = lambda s, a, b: FIXTURE
        fetched, new = monitor.run("2024-06-01", "2024-06-30", ["NVDA", "SPY"], conn)
        assert (fetched, new) == (3, 3)

        def boom(*_):
            raise ConnectionError("simulated API outage")

        monitor.client.fetch_corporate_actions = boom
        try:
            monitor.run("2024-06-01", "2024-06-30", ["NVDA"], conn)
            raise AssertionError("expected the outage to propagate")
        except ConnectionError:
            pass
    finally:
        monitor.client.fetch_corporate_actions = original
    statuses = [r[0] for r in conn.execute("SELECT status FROM fetch_runs ORDER BY id")]
    assert statuses == ["ok", "error"]


def test_lists_action_when_only_pay_date_is_in_window():
    """Ex-date already passed but cash arrives inside the window: still an event to expect."""
    import contextlib, io
    conn = fresh_db()
    db.upsert_actions(conn, [normalize("cash_dividends", {
        "id": "msft-div", "symbol": "MSFT", "rate": 0.98, "ex_date": "2026-11-19",
        "record_date": "2026-11-19", "payable_date": "2026-12-10", "process_date": "2026-12-10"})])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        monitor.print_actions(conn, "2026-12-09", "2027-01-08", ["MSFT"], set())
    assert "MSFT" in out.getvalue() and "2026-12-10" in out.getvalue()


# ---- Evening 2: expected position changes -------------------------------------------------

import impact


def _row(kind, rec):
    conn = fresh_db()
    db.upsert_actions(conn, [normalize(kind, rec)])
    return dict(conn.execute("SELECT * FROM corporate_actions").fetchone())


def test_forward_split_multiplies_shares_and_divides_price():
    c = impact.compute(_row("forward_splits", FIXTURE["forward_splits"][0]), 13)  # real NVDA record
    assert (c["qty_after"], c["price_factor"], c["event_date"]) == (130, 0.1, "2024-06-10")


def test_reverse_split_rounds_down_and_flags_cash_in_lieu():
    c = impact.compute(_row("reverse_splits", {"id": "rs", "symbol": "ABC", "old_rate": 10, "new_rate": 1,
                                               "ex_date": "2026-12-15"}), 25)
    assert c["qty_after"] == 2 and c["price_factor"] == 10
    assert "cash in lieu" in c["note"]


def test_cash_dividend_pays_on_pay_date():
    c = impact.compute(_row("cash_dividends", {"id": "d", "symbol": "MSFT", "rate": 0.98,
                                               "ex_date": "2026-11-19", "payable_date": "2026-12-10"}), 15)
    assert (c["cash"], c["event_date"], c["qty_after"]) == (14.70, "2026-12-10", None)


def test_stock_merger_swaps_into_acquirer():
    c = impact.compute(_row("stock_mergers", FIXTURE["stock_mergers"][0]), 100)
    assert (c["qty_after"], c["new_symbol"], c["new_symbol_qty"]) == (0, "NEWCO", 50)


def test_unknown_type_is_flagged_for_review_not_guessed():
    c = impact.compute(_row("worthless_removals", {"id": "w", "symbol": "ZZZ", "process_date": "2026-12-15"}), 10)
    assert c["needs_review"] == 1 and c["qty_after"] is None and c["cash"] is None


def test_expected_changes_only_for_held_names_and_are_stored():
    conn = fresh_db()
    rows = [normalize(k, rec) for k, recs in FIXTURE.items() for rec in recs]
    db.upsert_actions(conn, rows)
    changes = monitor.expected_changes(conn, "2024-06-01", "2024-06-30", {"NVDA": 13})
    assert [c["symbol"] for c in changes] == ["NVDA"]
    stored = conn.execute("SELECT symbol, qty_after FROM expected_changes").fetchall()
    assert [tuple(r) for r in stored] == [("NVDA", 130)]
    monitor.expected_changes(conn, "2024-06-01", "2024-06-30", {"NVDA": 13})  # re-run: no duplicates
    assert conn.execute("SELECT COUNT(*) FROM expected_changes").fetchone()[0] == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
