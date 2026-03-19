"""Basic tests for Reddit MCP server."""

from __future__ import annotations

import pytest

from reddit_mcp.utils import extract_post_id, format_timestamp, truncate_text


class TestExtractPostId:
    def test_full_url(self):
        url = "https://www.reddit.com/r/pathofexile/comments/abc123/some_title/"
        sub, pid = extract_post_id(url)
        assert sub == "pathofexile"
        assert pid == "abc123"

    def test_old_reddit(self):
        url = "https://old.reddit.com/r/python/comments/xyz789/post_title"
        sub, pid = extract_post_id(url)
        assert sub == "python"
        assert pid == "xyz789"

    def test_bare_id(self):
        sub, pid = extract_post_id("abc123")
        assert sub is None
        assert pid == "abc123"

    def test_invalid_raises(self):
        with pytest.raises(ValueError):
            extract_post_id("not a valid thing at all!!!")


class TestFormatTimestamp:
    def test_basic(self):
        result = format_timestamp(1700000000)
        assert "2023" in result
        assert "UTC" in result


class TestTruncateText:
    def test_short_text(self):
        assert truncate_text("hello", 100) == "hello"

    def test_long_text(self):
        result = truncate_text("a" * 200, 100)
        assert len(result) > 100
        assert "Truncated" in result
