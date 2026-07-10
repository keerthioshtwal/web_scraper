"""Shared helpers for the news scraper project."""

from __future__ import annotations

import csv
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from io import StringIO
from typing import Any, Dict, List, Optional

from config import EXPORTS_DIR

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Politics": ["president", "senate", "congress", "policy", "election", "minister", "government", "vote", "parliament"],
    "Business": ["market", "stocks", "economy", "finance", "bank", "investment", "deal", "trade", "company", "business"],
    "Technology": ["tech", "ai", "artificial intelligence", "software", "hardware", "startup", "innovation", "cyber", "security"],
    "Health": ["health", "virus", "pandemic", "medical", "hospital", "wellness", "disease", "vaccine"],
    "Science": ["science", "research", "climate", "space", "biology", "physics", "energy", "environment"],
    "Sports": ["football", "soccer", "tennis", "basketball", "cricket", "olympic", "match", "league", "world cup"],
    "Entertainment": ["movie", "film", "music", "celebrity", "award", "series", "television", "concert", "entertainment"],
    "Travel": ["travel", "tourism", "flight", "hotel", "destination", "holiday", "cruise"],
    "Culture": ["culture", "art", "culture", "festival", "heritage", "museum", "literature"],
    "General": ["news", "breaking", "live", "update"],
}

SENTIMENT_KEYWORDS: dict[str, list[str]] = {
    "positive": ["wins", "beats", "growth", "rise", "gain", "record", "surge", "positive", "upgraded", "optimis"],
    "negative": ["loss", "falls", "decline", "drop", "down", "crash", "arrest", "dead", "dies", "killed", "attack", "sentenced", "charges", "convicted", "concern"],
}


def normalize_text(value: Optional[str]) -> str:
    """Clean and normalize text content from scraped pages."""
    if not value:
        return ""
    return " ".join(value.replace("\n", " ").split()).strip()


def assign_category(headline: str) -> str:
    """Guess a category from the headline text."""
    if not headline:
        return "General"
    text = headline.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for keyword in keywords:
            if keyword in text:
                return category
    return "General"


def assign_sentiment(headline: str) -> str:
    """Very small rule-based sentiment guess: positive / negative / neutral."""
    if not headline:
        return "neutral"
    text = headline.lower()
    for cat, keywords in SENTIMENT_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                return cat
    return "neutral"


def slugify(value: str) -> str:
    """Create a filesystem-safe slug from a headline or title."""
    return "-".join(filter(None, value.lower().replace("/", " ").split())).replace("--", "-")


ENTITY_BLACKLIST = {
    "The", "A", "An", "In", "On", "At", "For", "And", "With", "From", "By", "It", "This", "That",
    "BBC", "CNN", "USA", "UK", "US",
}

ENTITY_ORG_KEYWORDS = {
    "University", "Institute", "Corporation", "Company", "Agency", "Bank", "Committee", "Office", "Group", "Council", "Department", "Ministry", "Press", "Media", "Network",
}

PLACE_GAZETTEER = {
    "United States", "United Kingdom", "England", "Scotland", "Wales", "Canada", "Australia", "India", "China", "France", "Germany", "Brazil", "Russia", "Japan", "Tokyo", "Beijing", "London", "Paris", "New York", "California", "Texas", "Washington", "Europe", "Asia",
}

PLACE_SUFFIXES = {
    "City", "State", "Country", "Island", "River", "Province", "County", "Region", "Valley", "Beach", "Lake", "Mountain", "Territory", "District",
}

ORG_SUFFIXES = {
    "Inc", "Corp", "LLC", "Ltd", "Company", "Group", "Bank", "University", "Agency", "Network", "Media", "Press", "Department", "Ministry", "Committee", "Office",
}

PERSON_FIRST_NAMES = {
    "James", "Mary", "John", "Patricia", "Robert", "Jennifer", "Michael", "Linda", "William", "Elizabeth", "David", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Charles", "Karen",
}

PERSON_MARKERS = {
    "Mr", "Mrs", "Ms", "Dr", "Senator", "President", "Prime", "Minister", "Governor", "Mayor", "Sir", "Dame",
}


def _looks_like_person(entity: str) -> bool:
    words = entity.split()
    if any(marker in words for marker in PERSON_MARKERS):
        return True
    if any(words[0] == name for name in PERSON_FIRST_NAMES):
        return True
    if len(words) == 2 and words[0].istitle() and words[1].istitle():
        return True
    return False


def _classify_entity(entity: str) -> str:
    """Classify an entity as Person, Place, or Org using lightweight heuristics."""
    cleaned = entity.strip()
    if any(keyword in cleaned for keyword in ENTITY_ORG_KEYWORDS):
        return "Org"
    if cleaned.isupper() and len(cleaned) <= 6:
        return "Org"
    if any(cleaned.endswith(suffix) for suffix in ORG_SUFFIXES):
        return "Org"
    if cleaned in PLACE_GAZETTEER:
        return "Place"
    if any(cleaned.endswith(suffix) for suffix in PLACE_SUFFIXES):
        return "Place"
    for place in PLACE_GAZETTEER:
        if place in cleaned:
            return "Place"
    if _looks_like_person(cleaned):
        return "Person"
    if len(cleaned.split()) >= 2:
        return "Person"
    return "Place"


def extract_entities(text: str) -> List[Dict[str, str]]:
    """Extract simple entity tags from the article headline/summary text."""
    if not text:
        return []
    candidates: dict[str, str] = {}
    text = re.sub(r"\s+", " ", text).strip()
    # Grab multi-word proper nouns like 'United States' or 'New York'
    for match in re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", text):
        if match.split()[0] not in ENTITY_BLACKLIST:
            candidates[match.strip()] = _classify_entity(match.strip())
    # Grab all-caps acronyms
    for match in re.findall(r"\b([A-Z]{2,})\b", text):
        if match not in ENTITY_BLACKLIST and len(match) <= 6:
            candidates[match] = _classify_entity(match)
    return [
        {"name": name, "type": candidates[name]}
        for name in sorted(candidates)[:5]
    ]


def _tokenize_text(text: str) -> List[str]:
    stopwords = {
        "that", "this", "with", "from", "about", "have", "just", "will", "your", "their", "there",
        "what", "when", "which", "more", "also", "news", "said", "after", "before", "over", "under",
    }
    return [w.lower() for w in re.findall(r"\b[\w']{3,}\b", text) if w.lower() not in stopwords]


def expand_compound_headlines(headlines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Split compound headline blobs (common from some sources like BBC) into individual items.

    Heuristic: if a headline contains multiple occurrences of a time marker like '3 hrs ago',
    split the string after each 'ago' when followed by a capital letter/number to produce
    smaller headline fragments. Each fragment inherits the original item's metadata.
    """
    if not headlines:
        return []
    out: List[Dict[str, Any]] = []
    split_pattern = re.compile(r'(?<=ago)\s+(?=[A-Z0-9])')
    for item in headlines:
        headline_text = (item.get("headline") or "").strip()
        # If there are multiple 'ago' tokens, likely multiple headlines concatenated
        if headline_text.count("ago") >= 2:
            fragments = split_pattern.split(headline_text)
            for frag in fragments:
                frag = frag.strip()
                if not frag:
                    continue
                new_item = dict(item)
                new_item["headline"] = frag
                # keep summary but avoid duplicating long combined summaries
                if new_item.get("summary") and len(new_item["summary"]) > 240:
                    new_item["summary"] = ""
                out.append(new_item)
        else:
            out.append(item)
    return out


def _build_trending_topics(texts: List[str], limit: int = 5) -> List[str]:
    if not texts:
        return []
    frequency: dict[str, int] = {}
    for text in texts:
        tokens = _tokenize_text(text)
        for n in range(1, 4):
            for i in range(len(tokens) - n + 1):
                phrase = " ".join(tokens[i : i + n])
                if len(phrase) < 4:
                    continue
                # favor longer multi-word phrases
                weight = 1 + (n - 1) * 2
                frequency[phrase] = frequency.get(phrase, 0) + weight
    topics = sorted(frequency.items(), key=lambda item: (-item[1], len(item[0]), item[0]))
    return [topic for topic, _ in topics[:limit]]


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"\b[\w']{3,}\b", text.lower()))


def _jaccard_similarity(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    intersection = len(left & right)
    union = len(left | right)
    return intersection / union if union else 0.0


def search_relevance_score(item: Dict[str, Any], query: str) -> int:
    if not query:
        return 0
    query_text = query.lower().strip()
    content = f"{item.get('headline', '')} {item.get('summary', '')}".lower()
    query_tokens = _token_set(query_text)
    content_tokens = _token_set(content)
    score = 0
    if query_text in content:
        score += 25
    score += len(query_tokens & content_tokens) * 20
    matcher = SequenceMatcher(None, query_text, item.get('headline', '').lower())
    score += int(matcher.ratio() * 50)
    return score


def fuzzy_search_headlines(headlines: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    if not query:
        return headlines
    scored = []
    for item in headlines:
        score = search_relevance_score(item, query)
        if score > 0:
            scored.append((score, item))
    if not scored:
        return headlines
    return [item for _, item in sorted(scored, key=lambda x: (-x[0], x[1].get('headline', '')))]


def cluster_headlines(headlines: List[Dict[str, Any]], threshold: float = 0.35) -> List[Dict[str, Any]]:
    clusters: List[Dict[str, Any]] = []
    for item in headlines:
        text_tokens = _token_set(f"{item.get('headline', '')} {item.get('summary', '')}")
        best_cluster = None
        best_similarity = 0.0
        for cluster in clusters:
            similarity = _jaccard_similarity(text_tokens, cluster["token_set"])
            if item.get("category") == cluster["category"]:
                similarity += 0.05
            if similarity > best_similarity:
                best_similarity = similarity
                best_cluster = cluster
        if best_cluster and best_similarity >= threshold:
            best_cluster["items"].append(item)
            best_cluster["token_set"] |= text_tokens
            best_cluster["sources"].add(item.get("source", "Unknown"))
            continue
        clusters.append({
            "headline": item.get("headline", ""),
            "summary": item.get("summary", ""),
            "link": item.get("link", ""),
            "publication_time": item.get("publication_time", ""),
            "publication_timestamp": item.get("publication_timestamp", ""),
            "category": item.get("category", "General"),
            "sentiment": item.get("sentiment", "neutral"),
            "entities": item.get("entities", []),
            "image": item.get("image"),
            "favicon": item.get("favicon"),
            "sources": {item.get("source", "Unknown")},
            "items": [item],
            "token_set": text_tokens,
        })
    for cluster in clusters:
        entity_counts: dict[str, int] = {}
        for item in cluster["items"]:
            for entity in item.get("entities", []):
                name = entity.get("name") if isinstance(entity, dict) else entity
                if name:
                    entity_counts[name] = entity_counts.get(name, 0) + 1
        cluster["cluster_entities"] = [name for name, _ in sorted(entity_counts.items(), key=lambda x: (-x[1], x[0]))[:5]]
        cluster["source_list"] = sorted(cluster["sources"])
        cluster["item_count"] = len(cluster["items"])
    return clusters


def deduplicate_headlines(headlines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove duplicate entries based on headline and link."""
    seen: set[str] = set()
    unique: List[Dict[str, Any]] = []
    for item in headlines:
        key = (item.get("headline") or "").strip().lower()
        link = (item.get("link") or "").strip().lower()
        fingerprint = f"{key}|{link}"
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        unique.append(item)
    return unique


from collections import Counter


def build_dashboard_stats(headlines: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute summary statistics for the headline dashboard."""
    sources = [item.get("source", "Unknown") for item in headlines]
    categories = [item.get("category", "General") for item in headlines if item.get("category")]
    sentiments = [item.get("sentiment", "neutral") for item in headlines if item.get("sentiment")]
    category_counts = Counter(categories)
    source_counts = Counter(sources)
    sentiment_counts = Counter(sentiments)
    ordered_categories = [category for category, _ in category_counts.most_common(4)]
    ordered_sources = [source for source, _ in source_counts.most_common(4)]
    overview_texts = [f"{item.get('headline', '')} {item.get('summary', '')}" for item in headlines]
    trending_topics = _build_trending_topics(overview_texts, limit=5)

    entity_counts: Counter = Counter()
    for item in headlines:
        for entity in item.get("entities", []):
            if isinstance(entity, dict):
                entity_counts[entity.get("name", "")] += 1
            else:
                entity_counts[entity] += 1

    top_entities = [
        {"name": name, "count": count}
        for name, count in entity_counts.most_common(5)
    ]

    positive_count = sentiment_counts.get("positive", 0)
    negative_count = sentiment_counts.get("negative", 0)
    neutral_count = sentiment_counts.get("neutral", 0)
    return {
        "total_headlines": len(headlines),
        "source_count": len(source_counts),
        "category_count": len(category_counts),
        "top_categories": ordered_categories,
        "top_sources": ordered_sources,
        "sentiment_counts": dict(sentiment_counts),
        "sentiment_summary": f"{positive_count} / {negative_count} / {neutral_count}",
        "trending_topics": trending_topics,
        "top_entities": top_entities,
        "latest_source": sources[0] if sources else "No data",
    }


def create_fallback_headlines(source: str = "all") -> List[Dict[str, Any]]:
    """Return friendly fallback headlines when live scraping fails."""
    fallback = [
        {
            "headline": "Global technology leaders discuss AI safety and governance",
            "source": "BBC News",
            "publication_time": "Just now",
            "category": "Technology",
            "link": "https://www.bbc.com/news",
            "summary": "A curated fallback item used when live scraping is temporarily unavailable.",
        },
        {
            "headline": "Markets stabilize as central banks signal measured policy changes",
            "source": "Reuters",
            "publication_time": "15 mins ago",
            "category": "Business",
            "link": "https://www.reuters.com",
            "summary": "A curated fallback item used when live scraping is temporarily unavailable.",
        },
        {
            "headline": "Public radio teams expand local reporting initiatives across the region",
            "source": "NPR",
            "publication_time": "35 mins ago",
            "category": "Culture",
            "link": "https://www.npr.org",
            "summary": "A curated fallback item used when live scraping is temporarily unavailable.",
        },
    ]
    if source != "all":
        return [item for item in fallback if source.lower() in item["source"].lower() or source == "all"]
    return fallback


def build_csv_response(headlines: List[Dict[str, Any]], source: str) -> str:
    """Create CSV content from the provided headlines."""
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=["headline", "source", "publication_time", "category", "link"])
    writer.writeheader()
    for item in headlines:
        writer.writerow(
            {
                "headline": item.get("headline", ""),
                "source": item.get("source", ""),
                "publication_time": item.get("publication_time", ""),
                "category": item.get("category", ""),
                "link": item.get("link", ""),
            }
        )
    csv_text = output.getvalue()
    output.close()
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    filename = f"headlines_{source}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    export_path = os.path.join(EXPORTS_DIR, filename)
    with open(export_path, "w", encoding="utf-8", newline="") as handle:
        handle.write(csv_text)
    return filename
