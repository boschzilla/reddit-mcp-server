"""Utility functions for Reddit MCP server."""

from __future__ import annotations

import re
from datetime import datetime, timezone


def extract_post_id(url_or_id: str) -> tuple[str | None, str]:
    """Extract subreddit and post ID from a Reddit URL or bare ID.

    Returns (subreddit, post_id). Subreddit may be None if only a bare ID
    is provided.
    """
    url_or_id = url_or_id.strip()

    # Full reddit URL: /r/subreddit/comments/post_id/...
    m = re.search(
        r"(?:reddit\.com|old\.reddit\.com)/r/([^/]+)/comments/([a-z0-9]+)",
        url_or_id,
    )
    if m:
        return m.group(1), m.group(2)

    # Bare post ID (base36 alphanumeric, typically 5-7 chars)
    if re.fullmatch(r"[a-z0-9]{4,10}", url_or_id):
        return None, url_or_id

    raise ValueError(f"Could not extract post ID from: {url_or_id}")


def truncate_text(text: str, max_chars: int = 50000) -> str:
    """Truncate text to a maximum character count."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n\n[Truncated — {len(text) - max_chars} characters omitted]"


def format_timestamp(utc: float) -> str:
    """Convert Unix timestamp to readable date string."""
    if utc == 0.0:
        return "unknown"
    dt = datetime.fromtimestamp(utc, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M UTC")
