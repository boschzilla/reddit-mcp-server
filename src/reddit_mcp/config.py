"""Configuration and backend creation."""

from __future__ import annotations


def create_backend():
    """Create the Reddit backend (Playwright-based)."""
    from .backend import RedditBackend

    return RedditBackend()
