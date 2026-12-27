import json
import os
import sqlite3
import zlib
from pathlib import Path

DATA = Path(os.environ.get("DATA", "/data"))
DB = DATA / "cbosa.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, hash BLOB NOT NULL, sprawa TEXT,
  sygnatura TEXT, sygn_norm TEXT, data TEXT, sad TEXT, rodzaj TEXT,
  wynik TEXT, wynik_txt TEXT, zrodlo TEXT);
CREATE INDEX IF NOT EXISTS docs_sygn ON docs(sygn_norm);
CREATE INDEX IF NOT EXISTS docs_data ON docs(data);
CREATE INDEX IF NOT EXISTS docs_sprawa ON docs(sprawa);
CREATE TABLE IF NOT EXISTS sprawy(sprawa TEXT PRIMARY KEY, j TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS odswiez(sprawa TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS texts(id INTEGER PRIMARY KEY, z BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS files(name TEXT PRIMARY KEY, size INTEGER, data TEXT,
  pelna INTEGER, status TEXT, ile INTEGER DEFAULT 0, nowe INTEGER DEFAULT 0, kiedy TEXT);
CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(head, body, content='',
  contentless_delete=1, tokenize="unicode61 remove_diacritics 0");
"""


def connect(write=False):
    if write:
        DATA.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(DB, timeout=60, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA cache_size=-400000")
        old = [r[1] for r in c.execute("PRAGMA table_info(docs)")]
        if old and "sprawa" not in old:        # baza z pierwszej wersji, jeszcze pusta
            for t in ("docs", "texts", "fts", "files"):
                c.execute(f"DROP TABLE IF EXISTS {t}")
        c.executescript(SCHEMA)
    else:
        c = sqlite3.connect(DB, timeout=30, isolation_level=None, check_same_thread=False)
        c.execute("PRAGMA query_only=1")
        c.execute("PRAGMA cache_size=-100000")
    c.row_factory = sqlite3.Row
    return c


def set_state(c, **kv):
    for k, v in kv.items():
        c.execute("INSERT INTO state VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                  (k, json.dumps(v, ensure_ascii=False)))


def get_state(c):
    return {r["k"]: json.loads(r["v"]) for r in c.execute("SELECT * FROM state")}


def get_case(c, sprawa):
    r = c.execute("SELECT j FROM sprawy WHERE sprawa=?", (sprawa,)).fetchone()
    return json.loads(r[0]) if r else None


def pack(o):
    return zlib.compress(json.dumps(o, ensure_ascii=False).encode(), 6)


def unpack(b):
    return json.loads(zlib.decompress(b))
