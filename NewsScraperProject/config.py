"""Configuration settings for the news scraper Flask application."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
EXPORTS_DIR = BASE_DIR / "exports"
REPORT_DIR = BASE_DIR / "report"
SCREENSHOTS_DIR = BASE_DIR / "screenshots"
DATABASE_PATH = BASE_DIR / "news_scraper.db"

CACHE_TTL_SECONDS = 300
REQUEST_TIMEOUT_SECONDS = 10
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

SOURCE_CONFIG = {
    "bbc": {
        "name": "BBC News",
        "url": "https://www.bbc.com/news",
        "parser": "parse_bbc",
    },
    "reuters": {
        "name": "Reuters",
        "url": "https://www.reuters.com/world",
        "parser": "parse_reuters",
    },
    "npr": {
        "name": "NPR",
        "url": "https://www.npr.org/sections/news/",
        "parser": "parse_npr",
    },
    "guardian": {
        "name": "The Guardian",
        "url": "https://www.theguardian.com/international",
        "parser": "parse_guardian",
    },
    "ap": {
        "name": "AP News",
        "url": "https://apnews.com/world-news",
        "parser": "parse_ap",
    },
    "cnn": {
        "name": "CNN",
        "url": "https://www.cnn.com",
        "parser": "parse_cnn",
    },
    "aljazeera": {
        "name": "Al Jazeera",
        "url": "https://www.aljazeera.com",
        "parser": "parse_aljazeera",
    },
    "foxnews": {
        "name": "Fox News",
        "url": "https://www.foxnews.com",
        "parser": "parse_foxnews",
    },
}


class Config:
    """Flask configuration values."""

    SECRET_KEY = "news-scraper-secret-key"
    CACHE_DIR = str(CACHE_DIR)
    EXPORTS_DIR = str(EXPORTS_DIR)
    REPORT_DIR = str(REPORT_DIR)
    SCREENSHOTS_DIR = str(SCREENSHOTS_DIR)

# Summarization settings
SUMMARIZE_ARTICLES = True
# Max number of sentences for extractive summaries
MAX_SUMMARY_SENTENCES = 2
