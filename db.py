"""SQLite helpers."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA.read_text())
    return conn


def upsert_actions(conn, rows: list[dict]) -> int:
    """Insert new actions, refresh existing ones. Returns how many were new."""
    ts = now()
    new = 0
    for r in rows:
        exists = conn.execute("SELECT 1 FROM corporate_actions WHERE id = ?", (r["id"],)).fetchone()
        if exists:
            conn.execute(
                """UPDATE corporate_actions SET action_type=?, symbol=?, effective_date=?, process_date=?,
                   record_date=?, payable_date=?, old_rate=?, new_rate=?, cash_rate=?, new_symbol=?,
                   raw_json=?, last_seen_at=? WHERE id=?""",
                (r["action_type"], r["symbol"], r["effective_date"], r["process_date"], r["record_date"],
                 r["payable_date"], r["old_rate"], r["new_rate"], r["cash_rate"], r["new_symbol"],
                 r["raw_json"], ts, r["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO corporate_actions (id, action_type, symbol, effective_date, process_date,
                   record_date, payable_date, old_rate, new_rate, cash_rate, new_symbol, raw_json,
                   first_seen_at, last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (r["id"], r["action_type"], r["symbol"], r["effective_date"], r["process_date"],
                 r["record_date"], r["payable_date"], r["old_rate"], r["new_rate"], r["cash_rate"],
                 r["new_symbol"], r["raw_json"], ts, ts),
            )
            new += 1
    conn.commit()
    return new


def log_run(conn, start, end, symbols, fetched, new, status, error=None) -> None:
    conn.execute(
        """INSERT INTO fetch_runs (ts, start_date, end_date, symbols, fetched, new_actions, status, error)
           VALUES (?,?,?,?,?,?,?,?)""",
        (now(), start, end, ",".join(symbols), fetched, new, status, error),
    )
    conn.commit()


def save_expected(conn, changes: list[dict]) -> None:
    ts = now()
    for c in changes:
        conn.execute(
            """INSERT OR REPLACE INTO expected_changes
               (action_id, symbol, action_type, event_date, qty_before, qty_after, new_symbol,
                new_symbol_qty, cash, price_factor, needs_review, note, computed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (c["action_id"], c["symbol"], c["action_type"], c["event_date"], c["qty_before"],
             c["qty_after"], c["new_symbol"], c["new_symbol_qty"], c["cash"], c["price_factor"],
             c["needs_review"], c["note"], ts),
        )
    conn.commit()
