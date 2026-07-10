"""SQLite persistence helper for news scraping history and analytics."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

from config import DATABASE_PATH, EXPORTS_DIR

DB_PATH = Path(DATABASE_PATH)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SQL_CREATE = [
    """CREATE TABLE IF NOT EXISTS articles (
        id INTEGER PRIMARY KEY,
        link TEXT UNIQUE,
        headline TEXT,
        summary TEXT,
        source TEXT,
        category TEXT,
        sentiment TEXT,
        publication_time TEXT,
        publication_timestamp TEXT,
        entities TEXT,
        last_seen TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS scrape_history (
        id INTEGER PRIMARY KEY,
        source TEXT,
        timestamp TEXT,
        success INTEGER,
        item_count INTEGER,
        message TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS search_history (
        id INTEGER PRIMARY KEY,
        query TEXT,
        source TEXT,
        category TEXT,
        sentiment TEXT,
        age TEXT,
        created_at TEXT
    )""",
]


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _get_connection() as conn:
        for stmt in SQL_CREATE:
            conn.execute(stmt)
        conn.commit()


def save_articles(articles: Iterable[Dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _get_connection() as conn:
        for item in articles:
            conn.execute(
                """INSERT INTO articles (link, headline, summary, source, category, sentiment, publication_time, publication_timestamp, entities, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(link) DO UPDATE SET
                    headline=excluded.headline,
                    summary=excluded.summary,
                    source=excluded.source,
                    category=excluded.category,
                    sentiment=excluded.sentiment,
                    publication_time=excluded.publication_time,
                    publication_timestamp=excluded.publication_timestamp,
                    entities=excluded.entities,
                    last_seen=excluded.last_seen
                """,
                (
                    item.get("link", ""),
                    item.get("headline", ""),
                    item.get("summary", ""),
                    item.get("source", ""),
                    item.get("category", ""),
                    item.get("sentiment", "neutral"),
                    item.get("publication_time", ""),
                    item.get("publication_timestamp", datetime.now(timezone.utc).isoformat()),
                    json.dumps(item.get("entities", []), ensure_ascii=False),
                    now,
                ),
            )
        conn.commit()


def save_scrape_event(source: str, success: bool, item_count: int, message: str = "") -> None:
    with _get_connection() as conn:
        conn.execute(
            """INSERT INTO scrape_history (source, timestamp, success, item_count, message)
            VALUES (?, ?, ?, ?, ?)""",
            (source, datetime.now(timezone.utc).isoformat(), int(success), item_count, message),
        )
        conn.commit()


def save_search_history(query: str, source: str, category: str, sentiment: str, age: str) -> None:
    if not query.strip():
        return
    with _get_connection() as conn:
        conn.execute(
            """INSERT INTO search_history (query, source, category, sentiment, age, created_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (query.strip(), source, category, sentiment, age, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        conn.execute(
            """DELETE FROM search_history WHERE id NOT IN (
                SELECT id FROM search_history ORDER BY created_at DESC LIMIT 20
            )"""
        )
        conn.commit()


def get_search_history(limit: int = 10) -> List[Dict[str, str]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT query, source, category, sentiment, age FROM search_history ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_source_reliability(limit: int = 8) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """SELECT source,
                      SUM(success) AS success_count,
                      COUNT(*) AS total_checks,
                      MAX(timestamp) AS last_check
                   FROM scrape_history
                   GROUP BY source
                   ORDER BY success_count DESC, last_check DESC
                   LIMIT ?""",
            (limit,),
        ).fetchall()
    result: List[Dict[str, Any]] = []
    for row in rows:
        success_count = row["success_count"] or 0
        total_checks = row["total_checks"] or 0
        ratio = round((success_count / total_checks) * 100, 1) if total_checks else 0.0
        result.append(
            {
                "source": row["source"],
                "success_rate": ratio,
                "checks": total_checks,
                "last_check": row["last_check"],
            }
        )
    return result


def get_recent_scrapes(limit: int = 10) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT source, timestamp, success, item_count, message FROM scrape_history ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_category_share() -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT category, COUNT(*) as count FROM articles GROUP BY category ORDER BY count DESC LIMIT 8"
        ).fetchall()
    return [dict(row) for row in rows]


def get_top_entities(limit: int = 5) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute("SELECT entities FROM articles WHERE entities IS NOT NULL").fetchall()
    counts: Dict[str, int] = {}
    for row in rows:
        entities = row["entities"]
        try:
            items = json.loads(entities)
        except Exception:
            continue
        for entity in items:
            name = entity.get("name") if isinstance(entity, dict) else entity
            if not name:
                continue
            counts[name] = counts.get(name, 0) + 1
    sorted_entities = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return [{"name": name, "count": count} for name, count in sorted_entities]
