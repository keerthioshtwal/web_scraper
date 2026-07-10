"""Scraping logic for multiple news sources using BeautifulSoup and Requests."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

from config import CACHE_DIR, CACHE_TTL_SECONDS, REQUEST_HEADERS, REQUEST_TIMEOUT_SECONDS, SOURCE_CONFIG
from database import init_db, save_articles, save_scrape_event
from utils import assign_category, assign_sentiment, deduplicate_headlines, extract_entities, normalize_text
from config import SUMMARIZE_ARTICLES, MAX_SUMMARY_SENTENCES
from summarizer import summarize_text


class NewsScraper:
    """Fetch and normalize headlines from several news outlets."""

    def __init__(self) -> None:
        self.cache_dir = Path(CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        init_db()
        # resilient HTTP session with retries and backoff
        self.session = requests.Session()
        retries = Retry(total=3, backoff_factor=0.6, status_forcelist=(429, 500, 502, 503, 504))
        adapter = HTTPAdapter(max_retries=retries)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def fetch_headlines(self, source: str = "all", query: str = "", force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Fetch headlines for a selected source or combine all sources."""
        source_key = source.lower()
        if source_key == "all":
            collected: List[Dict[str, Any]] = []
            for slug in SOURCE_CONFIG:
                collected.extend(self._fetch_from_source(slug, force_refresh=force_refresh))
            return deduplicate_headlines(collected)

        return self._fetch_from_source(source_key, force_refresh=force_refresh)

    def _fetch_from_source(self, source: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Fetch headlines for a single source with caching and error handling."""
        cache_path = self.cache_dir / f"{source}.json"
        if not force_refresh and cache_path.exists():
            age_seconds = time.time() - cache_path.stat().st_mtime
            if age_seconds < CACHE_TTL_SECONDS:
                try:
                    with cache_path.open("r", encoding="utf-8") as handle:
                        return json.load(handle)
                except (json.JSONDecodeError, OSError):
                    pass

        parser_name = SOURCE_CONFIG[source]["parser"]
        parser = getattr(self, parser_name)
        try:
            items = parser(source)
        except Exception as exc:
            items = []
            save_scrape_event(source, False, 0, str(exc))

        items = self._normalize_items(items, source)
        try:
            with cache_path.open("w", encoding="utf-8") as handle:
                json.dump(items, handle, indent=2)
        except OSError:
            pass
        save_articles(items)
        save_scrape_event(source, True, len(items), "Scrape completed")
        return items

    def _normalize_items(self, items: List[Dict[str, Any]], source: str) -> List[Dict[str, Any]]:
        """Ensure each item has the expected fields and a source label."""
        normalized: List[Dict[str, Any]] = []
        for item in items:
            headline = normalize_text(item.get("headline"))
            link = item.get("link") or ""
            if not headline:
                continue
            category = item.get("category") or assign_category(headline)
            sentiment = assign_sentiment(headline)
            # build favicon from link domain (best-effort)
            favicon = None
            try:
                domain = link.split("//", 1)[1].split("/")[0]
                favicon = f"https://www.google.com/s2/favicons?sz=64&domain={domain}"
            except Exception:
                favicon = None
            # generate or improve summary if configured
            summary = item.get("summary", "") or ""
            if SUMMARIZE_ARTICLES and (not summary or summary.startswith("Latest headline") or len(summary) < 30):
                link = link or ""
                if link:
                    try:
                        article_text = self._fetch_article_text(link)
                        if article_text and len(article_text) > 120:
                            summary = summarize_text(article_text, max_sentences=MAX_SUMMARY_SENTENCES)
                    except Exception:
                        summary = summary

            normalized.append(
                {
                    "headline": headline,
                    "source": SOURCE_CONFIG[source]["name"],
                    "publication_time": item.get("publication_time", "Recently published"),
                    "publication_timestamp": item.get("publication_timestamp") or datetime.now(timezone.utc).isoformat(),
                    "category": category,
                    "link": link,
                    "summary": summary or item.get("summary", ""),
                    "entities": extract_entities(f"{headline} {summary}"),
                    "image": item.get("image"),
                    "favicon": favicon,
                    "sentiment": sentiment,
                }
            )
        return deduplicate_headlines(normalized)

    def _fetch_article_text(self, url: str) -> str:
        """Attempt to fetch the article body using a few heuristics.

        Returns concatenated paragraph text when possible, or the meta
        description / og:description as a fallback.
        """
        try:
            response = self.session.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
            response.raise_for_status()
        except Exception:
            return ""

        soup = BeautifulSoup(response.text, "html.parser")
        # try <article>
        article = soup.find("article")
        parts: List[str] = []
        if article:
            for p in article.find_all("p"):
                text = normalize_text(p.get_text(" ", strip=True))
                if text:
                    parts.append(text)
        # fallback to meta description
        if not parts:
            meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
            if meta and meta.get("content"):
                return normalize_text(meta.get("content"))
            # otherwise collect main <p> elements
            for p in soup.find_all("p")[:8]:
                text = normalize_text(p.get_text(" ", strip=True))
                if text:
                    parts.append(text)
        return "\n".join(parts)

    def parse_bbc(self, source: str) -> List[Dict[str, Any]]:
        """Parse BBC headline cards from the homepage."""
        return self._parse_generic_source(source, ["h3", "h2", "article"], ["a[href]"])

    def parse_reuters(self, source: str) -> List[Dict[str, Any]]:
        """Parse Reuters headline links from the world news page."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def parse_npr(self, source: str) -> List[Dict[str, Any]]:
        """Parse NPR headlines from the news section."""
        return self._parse_generic_source(source, ["h3", "h2", "article"], ["a[href]"])

    def parse_guardian(self, source: str) -> List[Dict[str, Any]]:
        """Parse The Guardian links from the international feed."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def parse_ap(self, source: str) -> List[Dict[str, Any]]:
        """Parse AP News headlines from the homepage."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def parse_cnn(self, source: str) -> List[Dict[str, Any]]:
        """Parse CNN headline links from the homepage."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def parse_aljazeera(self, source: str) -> List[Dict[str, Any]]:
        """Parse Al Jazeera headlines from the homepage."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def parse_foxnews(self, source: str) -> List[Dict[str, Any]]:
        """Parse Fox News headlines from the homepage."""
        return self._parse_generic_source(source, ["h3", "h2", "a"], ["a[href]"])

    def _parse_generic_source(self, source: str, tag_candidates: List[str], selector_candidates: List[str]) -> List[Dict[str, Any]]:
        """Run a robust but lightweight parser against a news homepage."""
        url = SOURCE_CONFIG[source]["url"]
        try:
            response = self.session.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT_SECONDS)
            response.raise_for_status()
        except requests.RequestException:
            return []

        soup = BeautifulSoup(response.text, "html.parser")
        collected: List[Dict[str, Any]] = []
        seen_links: set[str] = set()
        for tag_name in tag_candidates:
            for element in soup.select(tag_name):
                link = None
                for selector in selector_candidates:
                    link_element = element.select_one(selector)
                    if link_element and link_element.get("href"):
                        link = link_element.get("href")
                        break
                if not link:
                    continue
                headline = normalize_text(element.get_text(" ", strip=True))
                if not headline or len(headline) < 12 or headline.lower().startswith("sign"):
                    continue
                if link in seen_links:
                    continue
                seen_links.add(link)
                # Try to extract an image within the element (if present)
                image = None
                img_el = element.select_one("img") or (link_element.select_one("img") if link_element else None)
                if img_el and img_el.get("src"):
                    img_src = img_el.get("src")
                    if img_src.startswith("http"):
                        image = img_src
                    else:
                        # Build absolute image URL
                        domain = url.split("//", 1)[1].split("/")[0]
                        image = f"https://{domain}{img_src}" if img_src.startswith("/") else f"https://{domain}/{img_src}"

                collected.append(
                    {
                        "headline": headline,
                        "link": link if link.startswith("http") else f"https://{url.split('//', 1)[1].split('/')[0]}{link}",
                        "publication_time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                        "category": "General",
                        "summary": "Latest headline fetched from the live feed.",
                        "image": image,
                    }
                )
                if len(collected) >= 8:
                    return collected
        return collected
