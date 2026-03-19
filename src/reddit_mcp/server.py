"""Reddit MCP Server — FastMCP server with all tool handlers."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from .config import create_backend
from .utils import extract_post_id, format_timestamp, truncate_text

mcp = FastMCP(
    "Reddit MCP Server",
    instructions="Browse subreddits, read posts and comments, search Reddit",
)

_backend = None


def _get_backend():
    global _backend
    if _backend is None:
        _backend = create_backend()
    return _backend


def _format_post_line(i: int, p) -> str:
    """Format a single post as a markdown list item."""
    parts = [f"{i}. **{p.title}**"]
    parts.append(f"   Score: {p.score} | Comments: {p.num_comments} | By: {p.author}")
    if p.flair:
        parts.append(f"   Flair: {p.flair}")
    parts.append(f"   Posted: {format_timestamp(p.created_utc)}")
    parts.append(f"   {p.permalink}")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Tool 1: reddit_top_posts
# ---------------------------------------------------------------------------
@mcp.tool()
async def reddit_top_posts(
    subreddit: str,
    sort: str = "hot",
    time_filter: str = "day",
    limit: int = 25,
) -> str:
    """Get top/hot/new posts from a subreddit.

    Args:
        subreddit: Subreddit name (e.g. "pathofexile", no r/ prefix)
        sort: Sort order — hot, new, top, rising, controversial
        time_filter: Time filter — hour, day, week, month, year, all (only for top/controversial)
        limit: Number of posts (1-100, default 25)
    """
    limit = max(1, min(100, limit))
    backend = _get_backend()
    posts = await backend.get_posts(subreddit, sort, time_filter, limit)

    if not posts:
        return f"No posts found in r/{subreddit}."

    lines = [f"r/{subreddit} — {sort}" + (f" ({time_filter})" if sort in ("top", "controversial") else "") + f" — {len(posts)} posts:\n"]
    for i, p in enumerate(posts, 1):
        lines.append(_format_post_line(i, p))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 2: reddit_post_detail
# ---------------------------------------------------------------------------
@mcp.tool()
async def reddit_post_detail(
    url: str,
    comment_sort: str = "top",
    comment_limit: int = 20,
) -> str:
    """Get a post's full text and top comments.

    Args:
        url: Reddit URL or post ID
        comment_sort: Comment sort — top, best, new, controversial, old
        comment_limit: Max comments to fetch (1-100, default 20)
    """
    comment_limit = max(1, min(100, comment_limit))
    subreddit, post_id = extract_post_id(url)
    backend = _get_backend()
    detail = await backend.get_post_detail(subreddit, post_id, comment_sort, comment_limit)

    p = detail.post
    lines = [
        f"# {p.title}",
        f"**r/{p.subreddit}** | Score: {p.score} ({p.upvote_ratio:.0%} upvoted) | {p.num_comments} comments",
        f"By u/{p.author} — {format_timestamp(p.created_utc)}",
    ]
    if p.flair:
        lines.append(f"Flair: {p.flair}")
    if p.selftext:
        lines.append(f"\n{truncate_text(p.selftext, 5000)}")
    elif not p.is_self:
        lines.append(f"\nLink: {p.url}")

    if detail.comments:
        lines.append(f"\n---\n**Comments** ({detail.total_comments_fetched} fetched, sorted by {comment_sort}):\n")
        for c in detail.comments:
            indent = "  " * c.depth
            score_str = f" [{c.score} pts]" if c.score else ""
            lines.append(f"{indent}**u/{c.author}**{score_str}")
            body = truncate_text(c.body, 1000)
            for body_line in body.split("\n"):
                lines.append(f"{indent}{body_line}")
            lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 3: reddit_search
# ---------------------------------------------------------------------------
@mcp.tool()
async def reddit_search(
    subreddit: str,
    query: str,
    sort: str = "relevance",
    time_filter: str = "all",
    limit: int = 25,
) -> str:
    """Search within a subreddit.

    Args:
        subreddit: Subreddit name (e.g. "pathofexile", no r/ prefix)
        query: Search query
        sort: Sort — relevance, hot, top, new, comments
        time_filter: Time filter — hour, day, week, month, year, all
        limit: Number of results (1-100, default 25)
    """
    limit = max(1, min(100, limit))
    backend = _get_backend()
    posts = await backend.search_subreddit(subreddit, query, sort, time_filter, limit)

    if not posts:
        return f"No results for '{query}' in r/{subreddit}."

    lines = [f"Search results for '{query}' in r/{subreddit} — {len(posts)} results:\n"]
    for i, p in enumerate(posts, 1):
        lines.append(_format_post_line(i, p))
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Tool 4: reddit_summarize_post
# ---------------------------------------------------------------------------
@mcp.tool()
async def reddit_summarize_post(
    url: str,
    comment_limit: int = 50,
) -> str:
    """Get a post with enough context for summarization (post body + top comments).

    Args:
        url: Reddit URL or post ID
        comment_limit: Max comments to include (1-200, default 50)
    """
    comment_limit = max(1, min(200, comment_limit))
    subreddit, post_id = extract_post_id(url)
    backend = _get_backend()
    detail = await backend.get_post_detail(subreddit, post_id, "top", comment_limit)

    p = detail.post
    lines = [
        f"# {p.title}",
        f"**r/{p.subreddit}** | Score: {p.score} ({p.upvote_ratio:.0%} upvoted) | {p.num_comments} comments",
        f"By u/{p.author} — {format_timestamp(p.created_utc)}",
    ]
    if p.flair:
        lines.append(f"Flair: {p.flair}")
    if p.selftext:
        lines.append(f"\n**Post Body:**\n{truncate_text(p.selftext, 10000)}")
    elif not p.is_self:
        lines.append(f"\nLink: {p.url}")

    if detail.comments:
        lines.append(f"\n---\n**Top {len(detail.comments)} Comments:**\n")
        for c in detail.comments:
            indent = "  " * c.depth
            lines.append(f"{indent}**u/{c.author}** [{c.score} pts]")
            body = truncate_text(c.body, 2000)
            for body_line in body.split("\n"):
                lines.append(f"{indent}{body_line}")
            lines.append("")

    lines.append("\nPlease provide a comprehensive summary of this post and the discussion.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    mcp.run()


if __name__ == "__main__":
    main()
