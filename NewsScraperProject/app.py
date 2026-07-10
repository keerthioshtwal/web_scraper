"""Main Flask application for the news scraping dashboard."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List

from flask import Flask, Response, flash, redirect, render_template, request, send_file, url_for
from markupsafe import Markup

from config import Config, SOURCE_CONFIG
from math import ceil
from scraper import NewsScraper
from database import get_search_history, save_search_history, get_source_reliability, get_category_share, get_top_entities, get_recent_scrapes
from utils import build_csv_response, build_dashboard_stats, cluster_headlines, create_fallback_headlines, fuzzy_search_headlines, expand_compound_headlines
import json

app = Flask(__name__)
app.config.from_object(Config)

scraper = NewsScraper()


@app.route("/")
def index() -> str:
    """Render the main dashboard page."""
    return render_template(
        "index.html",
        sources=sorted(SOURCE_CONFIG.items()),
        selected_source="all",
        selected_category="all",
        query="",
        sort="default",
        headlines=[],
        stats=None,
        clusters=[],
        search_history=[],
        source_reliability=[],
        category_share=[],
        top_entities=[],
        recent_scrapes=[],
    )


def _parse_age_filter(age_value: str) -> int:
    if age_value == "1h":
        return 60 * 60
    if age_value == "24h":
        return 24 * 60 * 60
    if age_value == "3d":
        return 3 * 24 * 60 * 60
    return 0


@app.route("/headlines", methods=["GET", "POST"])
def headlines() -> str:
    """Fetch headlines for the selected source and render results."""
    source = request.args.get("source", "all") or "all"
    selected_category = request.args.get("category", "all") or "all"
    selected_sentiment = request.args.get("sentiment", "all") or "all"
    selected_age = request.args.get("age", "all") or "all"
    query = request.args.get("q", "") or ""
    force_refresh = request.args.get("refresh", "0") == "1"
    sort = request.args.get("sort", "default") or "default"

    try:
        headlines_data = scraper.fetch_headlines(source=source, query=query, force_refresh=force_refresh)
        # Normalize any compound headline blobs into individual items (e.g., BBC bundles)
        headlines_data = expand_compound_headlines(headlines_data)
    except Exception:
        headlines_data = create_fallback_headlines(source)

    if not headlines_data:
        headlines_data = create_fallback_headlines(source)

    age_seconds = _parse_age_filter(selected_age)
    now = datetime.now(timezone.utc)
    filtered = []
    for item in headlines_data:
        if selected_category != "all" and item.get("category", "General") != selected_category:
            continue
        if selected_sentiment != "all" and item.get("sentiment", "neutral") != selected_sentiment:
            continue
        if age_seconds > 0:
            timestamp = item.get("publication_timestamp")
            if not timestamp:
                continue
            try:
                published = datetime.fromisoformat(timestamp)
            except ValueError:
                continue
            if (now - published).total_seconds() > age_seconds:
                continue
        filtered.append(item)
    if query:
        filtered = fuzzy_search_headlines(filtered, query)
    if sort == "alpha":
        filtered = sorted(filtered, key=lambda item: item.get("headline", "").lower())
    elif sort == "source":
        filtered = sorted(filtered, key=lambda item: item.get("source", "").lower())

    # Pagination
    try:
        page = int(request.args.get("page", "1"))
    except ValueError:
        page = 1
    try:
        page_size = int(request.args.get("page_size", "10"))
    except ValueError:
        page_size = 10
    total_items = len(filtered)
    total_pages = max(1, ceil(total_items / page_size)) if page_size > 0 else 1
    if page < 1:
        page = 1
    if page > total_pages:
        page = total_pages
    start = (page - 1) * page_size
    end = start + page_size
    page_items = filtered[start:end]
    clusters = cluster_headlines(filtered)

    stats = build_dashboard_stats(filtered)
    save_search_history(query, source, selected_category, selected_sentiment, selected_age)
    return render_template(
        "index.html",
        headlines=page_items,
        clusters=clusters,
        sources=sorted(SOURCE_CONFIG.items()),
        selected_source=source,
        selected_category=selected_category,
        selected_sentiment=selected_sentiment,
        selected_age=selected_age,
        query=query,
        stats=stats,
        sort=sort,
        page=page,
        total_pages=total_pages,
        page_size=page_size,
        total_items=total_items,
        search_history=get_search_history(6),
        source_reliability=get_source_reliability(6),
        category_share=get_category_share(),
        top_entities=get_top_entities(6),
        recent_scrapes=get_recent_scrapes(6),
    )


@app.route("/about")
def about() -> str:
    """Render the about page."""
    return render_template("about.html")


@app.route("/export")
def export_headlines() -> Response:
    """Export the current headlines to CSV."""
    source = request.args.get("source", "all") or "all"
    query = request.args.get("q", "") or ""
    try:
        headlines_data = scraper.fetch_headlines(source=source, query=query, force_refresh=False)
    except Exception:
        headlines_data = create_fallback_headlines(source)
    if query:
        headlines_data = [item for item in headlines_data if query.lower() in item.get("headline", "").lower()]
    filename = build_csv_response(headlines_data, source)
    export_path = os.path.join(app.config["EXPORTS_DIR"], filename)
    return send_file(export_path, as_attachment=True, download_name=filename)


@app.errorhandler(404)
def page_not_found(_: Any) -> str:
    """Render a polished 404 page."""
    return render_template("404.html"), 404


@app.route("/bookmark")
def bookmark() -> str:
    """Save a headline to the bookmarks file and redirect back."""
    headline = request.args.get("headline") or ""
    link = request.args.get("link") or ""
    source = request.args.get("source") or ""
    category = request.args.get("category") or "General"
    summary = request.args.get("summary") or ""

    if not headline or not link:
        flash("Invalid bookmark data.")
        return redirect(request.referrer or url_for("index"))

    bookmarks_path = os.path.join(app.config["EXPORTS_DIR"], "bookmarks.json")
    os.makedirs(app.config["EXPORTS_DIR"], exist_ok=True)
    try:
        if os.path.exists(bookmarks_path):
            with open(bookmarks_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        else:
            data = []
    except Exception:
        data = []

    # Avoid duplicates by headline+link
    fingerprint = f"{headline}|{link}"
    existing = {f"{item.get('headline', '')}|{item.get('link', '')}": item for item in data}
    if fingerprint in existing:
        flash("Headline already bookmarked.")
        return redirect(request.referrer or url_for("index"))

    data.append({
        "headline": headline,
        "link": link,
        "source": source,
        "category": category,
        "summary": summary,
    })

    try:
        with open(bookmarks_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        flash("Bookmarked headline.")
    except Exception:
        flash("Failed to save bookmark.")

    return redirect(request.referrer or url_for("index"))


@app.route("/bookmarks")
def bookmarks_view() -> str:
    """Render saved bookmarks."""
    bookmarks_path = os.path.join(app.config["EXPORTS_DIR"], "bookmarks.json")
    try:
        with open(bookmarks_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        data = []
    return render_template("bookmarks.html", bookmarks=data)


@app.route("/notes")
def notes_view() -> str:
    """Render saved notes."""
    notes_path = os.path.join(app.config["EXPORTS_DIR"], "notes.json")
    try:
        with open(notes_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        data = []
    return render_template("notes.html", notes=data)


@app.route("/note")
def note() -> str:
    """Render a note editor for a selected article."""
    return render_template(
        "note.html",
        headline=request.args.get("headline", ""),
        link=request.args.get("link", ""),
        source=request.args.get("source", ""),
        category=request.args.get("category", "General"),
        summary=request.args.get("summary", ""),
    )


@app.route("/note/save", methods=["POST"])
def save_note() -> str:
    """Save a note for an article."""
    headline = request.form.get("headline") or ""
    link = request.form.get("link") or ""
    source = request.form.get("source") or ""
    category = request.form.get("category") or "General"
    summary = request.form.get("summary") or ""
    note_text = request.form.get("note") or ""

    if not headline or not link:
        flash("Headline and link are required to save a note.")
        return redirect(request.referrer or url_for("index"))

    notes_path = os.path.join(app.config["EXPORTS_DIR"], "notes.json")
    os.makedirs(app.config["EXPORTS_DIR"], exist_ok=True)
    try:
        if os.path.exists(notes_path):
            with open(notes_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        else:
            data = []
    except Exception:
        data = []

    data.append({
        "headline": headline,
        "link": link,
        "source": source,
        "category": category,
        "summary": summary,
        "note": note_text,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    })

    try:
        with open(notes_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        flash("Note saved.")
    except Exception:
        flash("Failed to save note.")

    return redirect(url_for("notes_view"))


@app.route("/notes/export")
def export_notes() -> Response:
    """Download saved notes as a JSON file."""
    notes_path = os.path.join(app.config.get("EXPORTS_DIR", "exports"), "notes.json")
    if not os.path.exists(notes_path):
        os.makedirs(os.path.dirname(notes_path), exist_ok=True)
        with open(notes_path, "w", encoding="utf-8") as f:
            json.dump([], f)
    return send_file(notes_path, as_attachment=True, download_name="notes.json")


@app.route("/bookmarks/export")
def export_bookmarks() -> Response:
    """Download saved bookmarks as a JSON file."""
    bookmarks_path = os.path.join(app.config.get("EXPORTS_DIR", "exports"), "bookmarks.json")
    # ensure the file exists
    if not os.path.exists(bookmarks_path):
        # return an empty JSON file
        os.makedirs(os.path.dirname(bookmarks_path), exist_ok=True)
        with open(bookmarks_path, "w", encoding="utf-8") as f:
            json.dump([], f)
    return send_file(bookmarks_path, as_attachment=True, download_name="bookmarks.json")


@app.route("/bookmark/delete", methods=["POST"])
def delete_bookmark() -> str:
    """Delete a bookmark by link (best-effort)."""
    link = request.form.get("link") or request.args.get("link")
    if not link:
        flash("Missing bookmark identifier.")
        return redirect(url_for("bookmarks_view"))

    bookmarks_path = os.path.join(app.config["EXPORTS_DIR"], "bookmarks.json")
    try:
        with open(bookmarks_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        data = []

    # capture removed items for undo
    removed = [item for item in data if item.get("link") == link]
    new_data = [item for item in data if item.get("link") != link]
    try:
        with open(bookmarks_path, "w", encoding="utf-8") as handle:
            json.dump(new_data, handle, indent=2)
        # save last removed for undo (best-effort)
        if removed:
            last_path = os.path.join(app.config["EXPORTS_DIR"], "last_removed_bookmark.json")
            try:
                with open(last_path, "w", encoding="utf-8") as lf:
                    json.dump(removed[0], lf, indent=2)
                undo_url = url_for("undo_bookmark")
                flash(Markup(f"Bookmark removed. <a href=\"{undo_url}\">Undo</a>"))
            except Exception:
                flash("Bookmark removed.")
        else:
            flash("Bookmark removed.")
    except Exception:
        flash("Failed to remove bookmark.")

    return redirect(url_for("bookmarks_view"))


@app.route("/bookmark/undo")
def undo_bookmark() -> str:
    """Restore the last removed bookmark (best-effort)."""
    last_path = os.path.join(app.config["EXPORTS_DIR"], "last_removed_bookmark.json")
    bookmarks_path = os.path.join(app.config["EXPORTS_DIR"], "bookmarks.json")
    if not os.path.exists(last_path):
        flash("Nothing to undo.")
        return redirect(url_for("bookmarks_view"))
    try:
        with open(last_path, "r", encoding="utf-8") as lf:
            item = json.load(lf)
    except Exception:
        flash("Failed to read undo data.")
        return redirect(url_for("bookmarks_view"))

    try:
        if os.path.exists(bookmarks_path):
            with open(bookmarks_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        else:
            data = []
    except Exception:
        data = []

    # avoid duplicates
    if any(b.get("link") == item.get("link") for b in data):
        flash("Bookmark already exists.")
    else:
        data.append(item)
        try:
            with open(bookmarks_path, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2)
            flash("Bookmark restored.")
        except Exception:
            flash("Failed to restore bookmark.")

    try:
        os.remove(last_path)
    except Exception:
        pass

    return redirect(url_for("bookmarks_view"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
