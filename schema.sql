-- corp-actions-monitor schema (SQLite). Applied automatically by db.connect().

-- One row per corporate action, normalized across action types.
CREATE TABLE IF NOT EXISTS corporate_actions (
    id              TEXT PRIMARY KEY,          -- Alpaca's corporate action id
    action_type     TEXT NOT NULL,             -- forward_split, reverse_split, cash_dividend, ...
    symbol          TEXT NOT NULL,             -- the affected (old) symbol
    effective_date  TEXT,                      -- ex_date for splits/dividends, effective_date for mergers
    process_date    TEXT,
    record_date     TEXT,
    payable_date    TEXT,
    old_rate        REAL,                      -- splits: old shares (e.g. 1)
    new_rate        REAL,                      -- splits: new shares (e.g. 10)
    cash_rate       REAL,                      -- dividends / cash mergers: cash per share
    new_symbol      TEXT,                      -- mergers / spin-offs / name changes
    raw_json        TEXT NOT NULL,             -- full original record, so nothing is lost if a field is unmapped
    first_seen_at   TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ca_symbol ON corporate_actions (symbol);
CREATE INDEX IF NOT EXISTS idx_ca_effective ON corporate_actions (effective_date);

-- One row per fetch, so gaps and failures in the data pipeline are visible.
CREATE TABLE IF NOT EXISTS fetch_runs (
    id          INTEGER PRIMARY KEY,
    ts          TEXT NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    symbols     TEXT NOT NULL,
    fetched     INTEGER NOT NULL,
    new_actions INTEGER NOT NULL,
    status      TEXT NOT NULL,                 -- ok | error
    error       TEXT
);

-- What each corporate action should do to a held position. Reconciliation compares against this.
CREATE TABLE IF NOT EXISTS expected_changes (
    action_id     TEXT NOT NULL REFERENCES corporate_actions(id),
    symbol        TEXT NOT NULL,              -- position affected
    action_type   TEXT NOT NULL,
    event_date    TEXT,                       -- when the change should appear at the broker
    qty_before    REAL NOT NULL,
    qty_after     REAL,                       -- expected shares of `symbol` afterwards (NULL = unchanged)
    new_symbol    TEXT,                       -- shares received in another symbol, if any
    new_symbol_qty REAL,
    cash          REAL,                       -- expected cash in (dividends, cash mergers, cash in lieu)
    price_factor  REAL,                       -- multiply pre-event prices by this to compare (splits)
    needs_review  INTEGER NOT NULL DEFAULT 0, -- 1 = no automatic rule; a person must check it
    note          TEXT,
    computed_at   TEXT NOT NULL,
    PRIMARY KEY (action_id, symbol)
);
