"""Settings. Secrets come from the environment or a local .env file, never from code."""
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ALPACA_KEY = os.environ.get("ALPACA_API_KEY", "")
ALPACA_SECRET = os.environ.get("ALPACA_API_SECRET", "")

DATA_URL = "https://data.alpaca.markets/v1/corporate-actions"
PAPER_TRADING_URL = "https://paper-api.alpaca.markets"

DB_PATH = os.environ.get("CAM_DB", "corp_actions.db")

# Names checked every run, in addition to whatever the paper account currently holds.
WATCHLIST = ["SPY", "QQQ", "IWM", "DIA", "TLT", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL"]

# How far ahead to flag events.
LOOKAHEAD_TRADING_DAYS = 5
