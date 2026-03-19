"""Reddit backend — uses Playwright + old.reddit.com to bypass API blocks."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone

from .models import PostDetail, RedditComment, RedditPost


class RedditBackend:
    """Scrapes old.reddit.com via Playwright browser automation."""

    BASE = "https://old.reddit.com"

    def __init__(self):
        self._browser = None
        self._context = None
        self._lock = asyncio.Lock()

    async def _ensure_browser(self):
        """Lazy-init Playwright browser."""
        if self._browser is None:
            from playwright.async_api import async_playwright

            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.launch(headless=True)
            self._context = await self._browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                extra_http_headers={"Cookie": "over18=1"},
            )
            # Force old reddit preference
            await self._context.add_cookies([
                {"name": "reddit_session", "value": "", "domain": ".reddit.com", "path": "/"},
                {"name": "over18", "value": "1", "domain": ".reddit.com", "path": "/"},
            ])

    async def _fetch_page(self, url: str) -> str:
        """Navigate to URL and return the page's text content."""
        async with self._lock:
            await self._ensure_browser()
            page = await self._context.new_page()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(1000)
                content = await page.content()
                return content
            finally:
                await page.close()

    # ------------------------------------------------------------------
    # Posts listing
    # ------------------------------------------------------------------
    async def get_posts(
        self,
        subreddit: str,
        sort: str = "hot",
        time_filter: str = "day",
        limit: int = 25,
    ) -> list[RedditPost]:
        url = f"{self.BASE}/r/{subreddit}/{sort}/"
        if sort in ("top", "controversial"):
            url += f"?t={time_filter}"

        content = await self._fetch_page(url)
        posts = self._parse_listing_html(content, subreddit)
        return posts[:limit]

    # ------------------------------------------------------------------
    # Post detail + comments
    # ------------------------------------------------------------------
    async def get_post_detail(
        self,
        subreddit: str | None,
        post_id: str,
        comment_sort: str = "top",
        comment_limit: int = 20,
    ) -> PostDetail:
        if subreddit:
            url = f"{self.BASE}/r/{subreddit}/comments/{post_id}/?sort={comment_sort}"
        else:
            url = f"{self.BASE}/comments/{post_id}/?sort={comment_sort}"

        content = await self._fetch_page(url)
        post, comments = self._parse_post_page_html(content, subreddit or "", post_id)

        return PostDetail(
            post=post,
            comments=comments[:comment_limit],
            total_comments_fetched=len(comments),
        )

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    async def search_subreddit(
        self,
        subreddit: str,
        query: str,
        sort: str = "relevance",
        time_filter: str = "all",
        limit: int = 25,
    ) -> list[RedditPost]:
        from urllib.parse import quote_plus

        url = (
            f"{self.BASE}/r/{subreddit}/search?"
            f"q={quote_plus(query)}&restrict_sr=on&sort={sort}&t={time_filter}"
        )
        content = await self._fetch_page(url)
        # Search results use a different HTML structure than listings
        posts = self._parse_search_html(content, subreddit)
        if not posts:
            # Fallback to listing parser in case format changed
            posts = self._parse_listing_html(content, subreddit)
        return posts[:limit]

    # ------------------------------------------------------------------
    # HTML parsing helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _get_attr(tag: str, attr: str) -> str:
        """Extract a data attribute value from an HTML tag string."""
        m = re.search(rf'{attr}="([^"]*)"', tag)
        return m.group(1) if m else ""

    @staticmethod
    def _parse_listing_html(html: str, default_subreddit: str) -> list[RedditPost]:
        """Parse old.reddit.com listing page HTML into RedditPost objects."""
        posts = []

        # Split out each "thing" div (post container on old reddit)
        thing_pattern = re.compile(
            r'(<div[^>]*class="[^"]*\bthing\b[^"]*"[^>]*data-fullname="t3_[^"]*"[^>]*>)',
            re.DOTALL,
        )

        # Build title map: find all title links after each data-fullname
        title_pattern = re.compile(
            r'id="thing_(t3_[^"]*)".*?<a[^>]*class="[^"]*\btitle\b[^"]*"[^>]*>([^<]*)</a>',
            re.DOTALL,
        )
        titles = {}
        for m in title_pattern.finditer(html):
            titles[m.group(1)] = m.group(2).strip()

        # Build flair map
        flair_pattern = re.compile(
            r'id="thing_(t3_[^"]*)".*?<span[^>]*class="[^"]*linkflairlabel[^"]*"[^>]*title="([^"]*)"',
            re.DOTALL,
        )
        flairs = {}
        for m in flair_pattern.finditer(html):
            flairs[m.group(1)] = m.group(2).strip()

        # Build comments count map
        comments_pattern = re.compile(
            r'id="thing_(t3_[^"]*)".*?<a[^>]*class="[^"]*\bcomments\b[^"]*"[^>]*>(\d+)\s*comment',
            re.DOTALL,
        )
        comment_counts = {}
        for m in comments_pattern.finditer(html):
            comment_counts[m.group(1)] = int(m.group(2))

        # Build score map from the score likes span
        score_pattern = re.compile(
            r'id="thing_(t3_[^"]*)".*?<div[^>]*class="[^"]*\bscore\b[^"]*"[^>]*>.*?<span[^>]*class="[^"]*\bnumber\b[^"]*"[^>]*>([^<]*)</span>',
            re.DOTALL,
        )
        score_map = {}
        for m in score_pattern.finditer(html):
            s = m.group(2).replace(",", "").strip()
            try:
                score_map[m.group(1)] = int(s)
            except ValueError:
                pass

        ga = RedditBackend._get_attr

        for m in thing_pattern.finditer(html):
            tag = m.group(1)
            fullname = ga(tag, "data-fullname")
            if not fullname:
                continue

            author = ga(tag, "data-author") or "[deleted]"
            subreddit = ga(tag, "data-subreddit") or default_subreddit
            timestamp_ms = ga(tag, "data-timestamp")
            data_url = ga(tag, "data-url")
            permalink = ga(tag, "data-permalink")

            # Score: try data-score attr first, then score_map
            score_str = ga(tag, "data-score")
            score = int(score_str) if score_str.lstrip("-").isdigit() else score_map.get(fullname, 0)

            num_comments = comment_counts.get(fullname, 0)

            try:
                created_utc = float(timestamp_ms) / 1000.0
            except (ValueError, TypeError):
                created_utc = 0.0

            title = titles.get(fullname, "")
            flair = flairs.get(fullname)
            is_self = permalink == data_url or data_url.startswith("/r/")

            posts.append(
                RedditPost(
                    id=fullname,
                    title=title,
                    author=author,
                    subreddit=subreddit,
                    score=score,
                    upvote_ratio=0.0,
                    num_comments=num_comments,
                    created_utc=created_utc,
                    url=data_url if data_url.startswith("http") else f"https://old.reddit.com{data_url}",
                    permalink=f"https://old.reddit.com{permalink}",
                    selftext=None,
                    flair=flair,
                    is_self=is_self,
                )
            )

        return posts

    @staticmethod
    def _parse_post_page_html(
        html: str, subreddit: str, post_id: str
    ) -> tuple[RedditPost, list[RedditComment]]:
        """Parse an old.reddit.com post detail page."""

        # --- Post ---
        title_m = re.search(r'<a[^>]*class="[^"]*title[^"]*"[^>]*>([^<]*)</a>', html)
        title = title_m.group(1).strip() if title_m else ""

        score_m = re.search(r'<div[^>]*class="[^"]*score[^"]*"[^>]*>.*?<span[^>]*class="number">([^<]*)</span>', html, re.DOTALL)
        score = 0
        if score_m:
            score_str = score_m.group(1).replace(",", "").replace("•", "0")
            try:
                score = int(score_str)
            except ValueError:
                pass

        author_m = re.search(r'data-author="([^"]*)"', html)
        author = author_m.group(1) if author_m else "[deleted]"

        # Selftext
        selftext_m = re.search(
            r'<div[^>]*class="[^"]*usertext-body[^"]*"[^>]*>\s*<div[^>]*class="md"[^>]*>(.*?)</div>\s*</div>',
            html,
            re.DOTALL,
        )
        selftext = None
        if selftext_m:
            raw = selftext_m.group(1)
            selftext = re.sub(r"<[^>]+>", "", raw).strip()
            if not selftext:
                selftext = None

        num_comments_m = re.search(r'<a[^>]*class="[^"]*comments[^"]*"[^>]*>(\d+)\s*comment', html)
        num_comments = int(num_comments_m.group(1)) if num_comments_m else 0

        flair_m = re.search(r'<span[^>]*class="[^"]*linkflairlabel[^"]*"[^>]*>([^<]*)</span>', html)
        flair = flair_m.group(1).strip() if flair_m else None

        post = RedditPost(
            id=f"t3_{post_id}",
            title=title,
            author=author,
            subreddit=subreddit,
            score=score,
            upvote_ratio=0.0,
            num_comments=num_comments,
            created_utc=0.0,
            url=f"https://old.reddit.com/r/{subreddit}/comments/{post_id}/",
            permalink=f"https://old.reddit.com/r/{subreddit}/comments/{post_id}/",
            selftext=selftext,
            flair=flair,
            is_self=selftext is not None,
        )

        # --- Comments ---
        comments: list[RedditComment] = []
        # Match comment divs: data-fullname, data-author, and the comment body
        comment_pattern = re.compile(
            r'<div[^>]*class="[^"]*comment[^"]*"[^>]*data-fullname="(t1_[^"]*)"[^>]*'
            r'data-author="([^"]*)"[^>]*',
            re.DOTALL,
        )
        # Score in comment: <span class="score unvoted">X points</span>
        comment_score_pattern = re.compile(
            r'data-fullname="(t1_[^"]*)".*?<span[^>]*class="[^"]*score[^"]*unvoted[^"]*"[^>]*>'
            r'(\-?\d+)\s*point',
            re.DOTALL,
        )
        # Comment body
        comment_body_pattern = re.compile(
            r'data-fullname="(t1_[^"]*)".*?<div[^>]*class="[^"]*usertext-body[^"]*"[^>]*>'
            r'\s*<div[^>]*class="md"[^>]*>(.*?)</div>\s*</div>',
            re.DOTALL,
        )

        # Build lookup maps
        scores = {}
        for m in comment_score_pattern.finditer(html):
            scores[m.group(1)] = int(m.group(2))

        bodies = {}
        for m in comment_body_pattern.finditer(html):
            raw = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            bodies[m.group(1)] = raw

        seen = set()
        for m in comment_pattern.finditer(html):
            cid = m.group(1)
            if cid in seen:
                continue
            seen.add(cid)

            comments.append(
                RedditComment(
                    id=cid,
                    author=m.group(2),
                    body=bodies.get(cid, ""),
                    score=scores.get(cid, 0),
                    created_utc=0.0,
                    depth=0,
                    replies_count=0,
                )
            )

        return post, comments

    @staticmethod
    def _parse_search_html(html: str, default_subreddit: str) -> list[RedditPost]:
        """Parse old.reddit.com search results page."""
        posts = []

        # Search results: <div class="search-result ..."> with data-fullname
        result_pattern = re.compile(
            r'<div[^>]*class="[^"]*search-result[^"]*"[^>]*data-fullname="(t3_[^"]*)"[^>]*>.*?</div>\s*</div>\s*</div>',
            re.DOTALL,
        )

        for m in result_pattern.finditer(html):
            block = m.group(0)
            fullname = m.group(1)

            # Title
            title_m = re.search(r'<a[^>]*class="[^"]*search-title[^"]*"[^>]*>(.*?)</a>', block, re.DOTALL)
            title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else ""

            # Author
            author_m = re.search(r'<a[^>]*class="[^"]*author[^"]*"[^>]*>([^<]*)</a>', block)
            author = author_m.group(1).strip() if author_m else "[deleted]"

            # Subreddit
            sub_m = re.search(r'/r/([a-zA-Z0-9_]+)', block)
            subreddit = sub_m.group(1) if sub_m else default_subreddit

            # Score
            score_m = re.search(r'<span[^>]*class="[^"]*search-score[^"]*"[^>]*>(\d+)\s*point', block)
            score = int(score_m.group(1)) if score_m else 0

            # Comments
            comments_m = re.search(r'<a[^>]*class="[^"]*search-comments[^"]*"[^>]*>(\d+)\s*comment', block)
            num_comments = int(comments_m.group(1)) if comments_m else 0

            # Permalink
            link_m = re.search(r'<a[^>]*class="[^"]*search-title[^"]*"[^>]*href="([^"]*)"', block)
            permalink = link_m.group(1) if link_m else ""
            if permalink and not permalink.startswith("http"):
                permalink = f"https://old.reddit.com{permalink}"

            # Timestamp
            time_m = re.search(r'datetime="([^"]*)"', block)
            created_utc = 0.0
            if time_m:
                try:
                    dt = datetime.fromisoformat(time_m.group(1).replace("Z", "+00:00"))
                    created_utc = dt.timestamp()
                except (ValueError, TypeError):
                    pass

            posts.append(
                RedditPost(
                    id=fullname,
                    title=title,
                    author=author,
                    subreddit=subreddit,
                    score=score,
                    upvote_ratio=0.0,
                    num_comments=num_comments,
                    created_utc=created_utc,
                    url=permalink,
                    permalink=permalink,
                    selftext=None,
                    flair=None,
                    is_self=True,
                )
            )

        return posts

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if hasattr(self, "_pw") and self._pw:
            await self._pw.stop()
