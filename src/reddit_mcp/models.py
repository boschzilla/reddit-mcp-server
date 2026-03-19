"""Pydantic models for Reddit data."""

from __future__ import annotations

from pydantic import BaseModel


class RedditPost(BaseModel):
    id: str
    title: str
    author: str
    subreddit: str
    score: int
    upvote_ratio: float
    num_comments: int
    created_utc: float
    url: str
    permalink: str
    selftext: str | None = None
    flair: str | None = None
    is_self: bool = False
    thumbnail: str | None = None
    domain: str | None = None


class RedditComment(BaseModel):
    id: str
    author: str
    body: str
    score: int
    created_utc: float
    depth: int = 0
    replies_count: int = 0


class PostDetail(BaseModel):
    post: RedditPost
    comments: list[RedditComment]
    total_comments_fetched: int
