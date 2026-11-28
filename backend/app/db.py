"""SQLite persistence. One connection per call (thread-safe, WAL mode)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterable

from .config import settings

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker TEXT NOT NULL,
    name TEXT,
    sector TEXT,
    qty REAL NOT NULL DEFAULT 0,
    avg_price REAL NOT NULL DEFAULT 0,
    buy_date TEXT,
    aliases TEXT
);
CREATE TABLE IF NOT EXISTS tech_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    started_at REAL,
    finished_at REAL,
    status TEXT,
    trigger TEXT,
    send_email INTEGER,
    stats TEXT
);
CREATE TABLE IF NOT EXISTS run_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    ts REAL,
    agent TEXT,
    type TEXT,
    message TEXT,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_runlog_run ON run_log(run_id);
CREATE TABLE IF NOT EXISTS run_outputs (
    run_id TEXT,
    key TEXT,
    data TEXT,
    PRIMARY KEY (run_id, key)
);
CREATE TABLE IF NOT EXISTS stories (
    id TEXT PRIMARY KEY,
    run_id TEXT,
    created_at REAL,
    title TEXT,
    url TEXT,
    category TEXT,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_stories_created ON stories(created_at);
CREATE TABLE IF NOT EXISTS event_threads (
    id TEXT PRIMARY KEY,
    title TEXT,
    summary TEXT,
    keywords TEXT,
    entities TEXT,
    status TEXT,
    created_at REAL,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS thread_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id TEXT,
    story_id TEXT,
    ts REAL,
    title TEXT,
    summary TEXT,
    url TEXT,
    source TEXT,
    UNIQUE(thread_id, story_id)
);
CREATE TABLE IF NOT EXISTS forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id TEXT,
    run_id TEXT,
    created_at REAL,
    data TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY,
    created_at REAL,
    response TEXT
);
"""


@contextmanager
def connect():
    with _lock:
        conn = sqlite3.connect(settings.db_path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]


def one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    with connect() as c:
        cur = c.execute(sql, tuple(params))
        return cur.lastrowid


def executemany(sql: str, rows: list[tuple]) -> None:
    if not rows:
        return
    with connect() as c:
        c.executemany(sql, rows)


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def loads(s: str | None, default: Any = None) -> Any:
    if not s:
        return default
    try:
        return json.loads(s)
    except Exception:
        return default


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------- profile

DEFAULT_PROFILE: dict = {
    "name": "Abhi",
    "email": "",
    "city": "Bengaluru",
    "home": {"label": "Koramangala", "lat": 12.9352, "lon": 77.6245},
    "office": {"label": "Manyata Tech Park", "lat": 13.0475, "lon": 77.6210},
    "vehicle": "bike",
    "commute_out": "09:00",
    "commute_back": "18:30",
    "route_landmarks": ["Koramangala", "Ejipura", "Domlur", "Old Airport Road", "Hebbal", "Outer Ring Road", "Nagawara", "Manyata"],
    "alt_modes": "Metro (Purple + Yellow lines), Namma Yatri / Uber cab, BMTC Vayu Vajra bus",
    "work_days": [0, 1, 2, 3, 4],
    "risk_profile": "moderate",
    "idle_cash": 1000000,
    "monthly_sip": 20000,
    "interests": ["markets", "technology", "AI", "cricket", "geopolitics", "Bengaluru"],
    "household": ["uses LPG cylinder", "two-wheeler owner"],
    "brief_time": "08:00",
}

DEFAULT_TECH: dict = {
    "role": "Student / AI engineer",
    "skills": ["Python", "FastAPI", "React", "LLM agents", "LangGraph", "PyTorch", "SQL"],
    "projects": ["Apex Mind: multi-agent news & decision engine", "RAG chatbot for college notes"],
    "learning_goals": ["agentic AI", "MLOps", "system design"],
    "dependencies": "fastapi==0.110.0\nrequests==2.19.0\njinja2==2.10\nlangchain==0.0.300\nreact@18.2.0\naxios@0.21.1",
}

# avg_price 0 = "bought ~6 months ago": the Wealth agent fills it from price history on first run.
DEMO_HOLDINGS = [
    ("RELIANCE.NS", "Reliance Industries", "Energy", 40, 0.0, "Reliance,RIL,Jio"),
    ("TCS.NS", "Tata Consultancy Services", "IT", 15, 0.0, "TCS,Tata Consultancy"),
    ("HDFCBANK.NS", "HDFC Bank", "Banking", 50, 0.0, "HDFC Bank"),
    ("INFY.NS", "Infosys", "IT", 30, 0.0, "Infosys"),
    ("ITC.NS", "ITC", "FMCG", 100, 0.0, "ITC"),
]


def get_profile() -> dict:
    row = one("SELECT data FROM user_profile WHERE id=1")
    if not row:
        return dict(DEFAULT_PROFILE)
    return {**DEFAULT_PROFILE, **loads(row["data"], {})}


def save_profile(data: dict) -> dict:
    merged = {**get_profile(), **data}
    execute("INSERT OR REPLACE INTO user_profile(id, data) VALUES (1, ?)", (dumps(merged),))
    return merged


def get_tech_profile() -> dict:
    row = one("SELECT data FROM tech_profile WHERE id=1")
    if not row:
        return dict(DEFAULT_TECH)
    return {**DEFAULT_TECH, **loads(row["data"], {})}


def save_tech_profile(data: dict) -> dict:
    merged = {**get_tech_profile(), **data}
    execute("INSERT OR REPLACE INTO tech_profile(id, data) VALUES (1, ?)", (dumps(merged),))
    return merged


def get_holdings() -> list[dict]:
    rows = query("SELECT * FROM holdings ORDER BY id")
    for r in rows:
        r["aliases"] = [a.strip() for a in (r.get("aliases") or "").split(",") if a.strip()]
    return rows


def seed_demo_if_empty() -> None:
    if not one("SELECT id FROM user_profile WHERE id=1"):
        save_profile({})
    if not one("SELECT id FROM tech_profile WHERE id=1"):
        save_tech_profile({})
    if not one("SELECT id FROM holdings LIMIT 1") and not one("SELECT id FROM runs LIMIT 1"):
        executemany(
            "INSERT INTO holdings(ticker, name, sector, qty, avg_price, aliases) VALUES (?,?,?,?,?,?)",
            DEMO_HOLDINGS,
        )


# ---------------------------------------------------------------- runs

def save_output(run_id: str, key: str, data: Any) -> None:
    execute("INSERT OR REPLACE INTO run_outputs(run_id, key, data) VALUES (?,?,?)", (run_id, key, dumps(data)))


def latest_output(key: str) -> Any:
    row = one(
        """SELECT o.data FROM run_outputs o JOIN runs r ON r.id = o.run_id
           WHERE o.key = ? ORDER BY r.started_at DESC LIMIT 1""",
        (key,),
    )
    return loads(row["data"]) if row else None


def now() -> float:
    return time.time()
