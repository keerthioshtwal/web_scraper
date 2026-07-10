"""Lightweight extractive summarizer used as a fallback when no heavy ML libs are available."""

from __future__ import annotations

import re
from collections import Counter
from typing import List

STOPWORDS = {
    "the",
    "and",
    "is",
    "in",
    "to",
    "of",
    "a",
    "for",
    "on",
    "with",
    "as",
    "by",
    "at",
    "from",
    "that",
    "this",
    "an",
}


def _split_sentences(text: str) -> List[str]:
    # naive sentence splitter
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _word_tokens(text: str) -> List[str]:
    words = re.findall(r"\w+", text.lower())
    return [w for w in words if w not in STOPWORDS]


def summarize_text(text: str, max_sentences: int = 2) -> str:
    """Return a short extractive summary (top scored sentences).

    This is a small, dependency-free fallback summarizer based on word
    frequency scoring. It works reasonably well for short article bodies.
    """
    if not text:
        return ""
    sentences = _split_sentences(text)
    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    words = _word_tokens(text)
    if not words:
        return sentences[0]

    freq = Counter(words)

    # score sentences by sum of token frequencies
    scored = []
    for i, s in enumerate(sentences):
        s_words = _word_tokens(s)
        score = sum(freq.get(w, 0) for w in s_words)
        scored.append((i, score, s))

    # pick top sentences and return them in original order
    top = sorted(scored, key=lambda t: t[1], reverse=True)[:max_sentences]
    top_indices = sorted([t[0] for t in top])
    selected = [sentences[i] for i in top_indices]
    return " ".join(selected)
