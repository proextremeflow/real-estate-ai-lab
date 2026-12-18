"""SQLite storage for the platform: listings (own portal and imported), price history, users,
sessions, saved searches, notices (DSA), moderation decisions and an audit log.

One file, standard library only. JSON columns hold structured details (features, energy data,
seller). Every listing keeps its source, its kind of price and whether it is synthetic.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY,
  source TEXT NOT NULL,              -- 'portal' (own ads), 'synthetic', connector id
  source_url TEXT,
  price_kind TEXT NOT NULL CHECK (price_kind IN ('asking','transaction')),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('draft','active','sold','withdrawn','blocked')),
  property_type TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  locality TEXT NOT NULL,
  lat REAL, lon REAL,
  distance_to_sea_m REAL,
  area_m2 REAL NOT NULL CHECK (area_m2 > 0),
  plot_area_m2 REAL,
  rooms INTEGER,
  floor INTEGER,
  year_built INTEGER,
  condition TEXT,
  price_pln REAL NOT NULL CHECK (price_pln > 0),
  observed_on TEXT NOT NULL,         -- date the price was seen / the deed was signed
  first_seen TEXT NOT NULL,
  features TEXT NOT NULL DEFAULT '{}',
  energy TEXT NOT NULL DEFAULT '{}',
  seller TEXT NOT NULL DEFAULT '{}',
  owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS listings_search ON listings(price_kind, status, locality, property_type);
CREATE TABLE IF NOT EXISTS price_history (
  listing_id TEXT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  on_date TEXT NOT NULL, price_pln REAL NOT NULL, PRIMARY KEY (listing_id, on_date));
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', created_at TEXT NOT NULL,
  marketing_consent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saved_searches (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  query TEXT NOT NULL, filters TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notices (                -- DSA art. 16 notice and action
  id INTEGER PRIMARY KEY AUTOINCREMENT, listing_id TEXT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  reason TEXT NOT NULL, explanation TEXT NOT NULL, reporter_email TEXT, created_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open', decision TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
"""

JSON_FIELDS = ("features", "energy", "seller")
COLUMNS = ("id", "source", "source_url", "price_kind", "status", "property_type", "title", "description", "locality",
           "lat", "lon", "distance_to_sea_m", "area_m2", "plot_area_m2", "rooms", "floor", "year_built", "condition",
           "price_pln", "observed_on", "first_seen", "features", "energy", "seller", "owner_id", "synthetic")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # ---------- listings ----------
    def put_listing(self, row: dict[str, Any], history: Iterable[tuple[str, float]] = ()) -> str:
        data = {key: row.get(key) for key in COLUMNS}
        for key in JSON_FIELDS:
            data[key] = json.dumps(data[key] or {}, ensure_ascii=False)
        data["status"] = data["status"] or "active"
        data["first_seen"] = data["first_seen"] or data["observed_on"]
        data["synthetic"] = 1 if data["synthetic"] else 0
        with self._lock, self.db:
            self.db.execute(f"INSERT OR REPLACE INTO listings ({','.join(COLUMNS)}) VALUES ({','.join('?' * len(COLUMNS))})",
                            [data[key] for key in COLUMNS])
            self.db.executemany("INSERT OR REPLACE INTO price_history VALUES (?,?,?)",
                                [(data["id"], day, price) for day, price in history])
        return data["id"]

    def listing(self, listing_id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
        return self._row(row) if row else None

    def listings(self, where: str = "1=1", params: Iterable[Any] = ()) -> list[dict]:
        return [self._row(r) for r in self.db.execute(f"SELECT * FROM listings WHERE {where}", tuple(params))]

    def history(self, listing_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT on_date, price_pln FROM price_history WHERE listing_id = ? ORDER BY on_date", (listing_id,))]

    def histories(self) -> dict[str, list[tuple[str, float]]]:
        out: dict[str, list[tuple[str, float]]] = {}
        for r in self.db.execute("SELECT listing_id, on_date, price_pln FROM price_history ORDER BY on_date"):
            out.setdefault(r[0], []).append((r[1], r[2]))
        return out

    def set_status(self, listing_id: str, status: str) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE listings SET status = ? WHERE id = ?", (status, listing_id))

    def count(self, where: str = "1=1", params: Iterable[Any] = ()) -> int:
        return self.db.execute(f"SELECT COUNT(*) FROM listings WHERE {where}", tuple(params)).fetchone()[0]

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        out = dict(row)
        for key in JSON_FIELDS:
            out[key] = json.loads(out[key] or "{}")
        out["synthetic"] = bool(out["synthetic"])
        return out

    # ---------- generic helpers ----------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock, self.db:
            return self.db.execute(sql, tuple(params))

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        row = self.db.execute(sql, tuple(params)).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, tuple(params))]

    def audit(self, actor: str, action: str, detail: dict) -> None:
        self.execute("INSERT INTO audit (at, actor, action, detail) VALUES (?,?,?,?)",
                     (now_iso(), actor, action, json.dumps(detail, ensure_ascii=False)))
