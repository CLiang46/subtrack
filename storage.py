"""SQLite persistence so users can accumulate history and set a budget."""
import sqlite3

import pandas as pd

DB = "subtrack.db"


def _conn(path=DB):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS tx (date TEXT, description TEXT, amount REAL, category TEXT,"
              " UNIQUE(date, description, amount))")
    c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value REAL)")
    return c


def save_transactions(df: pd.DataFrame, path=DB) -> int:
    """Insert new rows, ignoring duplicates. Returns number added."""
    with _conn(path) as c:
        before = c.total_changes
        c.executemany(
            "INSERT OR IGNORE INTO tx VALUES (?,?,?,?)",
            [(d.strftime("%Y-%m-%d"), n, a, cat) for d, n, a, cat in
             zip(df["date"], df["description"], df["amount"], df["category"])],
        )
        return c.total_changes - before


def load_history(path=DB) -> pd.DataFrame:
    with _conn(path) as c:
        df = pd.read_sql("SELECT * FROM tx ORDER BY date", c)
    df["date"] = pd.to_datetime(df["date"])
    return df


def set_budget(value: float, path=DB):
    with _conn(path) as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES ('budget', ?)", (value,))


def get_budget(path=DB, default=150.0) -> float:
    with _conn(path) as c:
        row = c.execute("SELECT value FROM settings WHERE key='budget'").fetchone()
    return row[0] if row else default
