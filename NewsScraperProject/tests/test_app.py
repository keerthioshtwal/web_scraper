import os
import json
from pathlib import Path
from app import app
from config import EXPORTS_DIR


def test_homepage_renders():
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 200
    assert b"NewsPulse" in response.data


def test_headlines_route_returns_data():
    client = app.test_client()
    response = client.get("/headlines?source=all&q=technology")
    assert response.status_code == 200
    assert b"Headlines" in response.data


def test_export_notes_and_bookmarks_files_exist():
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    notes_path = Path(EXPORTS_DIR) / "notes.json"
    bookmarks_path = Path(EXPORTS_DIR) / "bookmarks.json"
    notes_path.write_text(json.dumps([], indent=2), encoding="utf-8")
    bookmarks_path.write_text(json.dumps([], indent=2), encoding="utf-8")

    client = app.test_client()
    note_resp = client.get("/notes/export")
    bookmark_resp = client.get("/bookmarks/export")

    assert note_resp.status_code == 200
    assert bookmark_resp.status_code == 200
