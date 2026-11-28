"""HTTP + RSS + article extraction helpers."""
from __future__ import annotations

import asyncio
import calendar
import html
import re
import time
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import feedparser
import httpx
import yaml

from ..config import settings

SOURCES = yaml.safe_load((Path(__file__).resolve().parent.parent / "sources.yaml").read_text(encoding="utf-8"))
HEADERS = {"User-Agent": settings.user_agent, "Accept-Language": "en-IN,en;q=0.9"}


def domain_of(url: str) -> str:
    d = urlparse(url or "").netloc.lower()
    return d[4:] if d.startswith("www.") else d


def reputation(domain_or_url: str) -> int:
    d = domain_of(domain_or_url) if "/" in domain_or_url else domain_or_url.lower()
    rep = SOURCES.get("reputation", {})
    parts = d.split(".")
    for i in range(len(parts) - 1):
        cand = ".".join(parts[i:])
        if cand in rep:
            return int(rep[cand])
    return 55


def clean_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def client(timeout: float = 12) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, headers=HEADERS, follow_redirects=True)


async def get_json(url: str, params: dict | None = None, headers: dict | None = None, timeout: float = 15):
    async with client(timeout) as c:
        r = await c.get(url, params=params, headers=headers)
        r.raise_for_status()
        return r.json()


async def fetch_feed(c: httpx.AsyncClient, url: str, limit: int = 12) -> list[dict]:
    r = await c.get(url)
    r.raise_for_status()
    parsed = await asyncio.to_thread(feedparser.parse, r.content)
    items = []
    for e in parsed.entries[:limit]:
        ts = None
        for key in ("published_parsed", "updated_parsed"):
            if e.get(key):
                ts = calendar.timegm(e[key])
                break
        src = ""
        if e.get("source") and isinstance(e.get("source"), dict):
            src = e["source"].get("title", "")
        items.append(
            {
                "title": clean_html(e.get("title", "")),
                "url": e.get("link", ""),
                "summary": clean_html(e.get("summary", ""))[:800],
                "published": ts or time.time(),
                "publisher": src,
                "tags": [t.get("term", "") for t in e.get("tags", [])][:6] if e.get("tags") else [],
            }
        )
    return items


async def google_news(query: str, limit: int = 10, days: int = 3) -> list[dict]:
    """Google News RSS search — free, no key. Used for holdings, claims and local alerts."""
    url = f"https://news.google.com/rss/search?q={quote_plus(query + f' when:{days}d')}&hl=en-IN&gl=IN&ceid=IN:en"
    async with client() as c:
        try:
            items = await fetch_feed(c, url, limit)
        except Exception:
            return []
    for it in items:
        # Google titles look like "Headline - Publisher"
        if " - " in it["title"] and not it["publisher"]:
            it["title"], it["publisher"] = it["title"].rsplit(" - ", 1)
        elif it["publisher"] and it["title"].endswith(" - " + it["publisher"]):
            it["title"] = it["title"][: -len(" - " + it["publisher"])]
    return items


def _extract(html_text: str, url: str) -> str:
    try:
        import trafilatura

        text = trafilatura.extract(html_text, url=url, include_comments=False, include_tables=False, favor_precision=True)
        return text or ""
    except Exception:
        return ""


async def fetch_article(c: httpx.AsyncClient, url: str) -> str:
    r = await c.get(url)
    r.raise_for_status()
    if "html" not in r.headers.get("content-type", "html"):
        return ""
    return await asyncio.to_thread(_extract, r.text, str(r.url))


PUBLISHER_REP = {
    "the hindu": 88, "indian express": 85, "the indian express": 85, "ndtv": 78, "times of india": 74,
    "the times of india": 74, "economic times": 82, "the economic times": 82, "livemint": 84, "mint": 84,
    "moneycontrol": 78, "business standard": 85, "reuters": 92, "bbc": 90, "the guardian": 86, "al jazeera": 80,
    "hindustan times": 78, "deccan herald": 80, "cnbc": 82, "cnbc tv18": 80, "bloomberg": 90, "financial express": 80,
    "the print": 76, "theprint": 76, "scroll.in": 74, "india today": 74, "zee business": 66, "business today": 76,
    "associated press": 92, "ap news": 92, "pib": 90, "press information bureau": 90, "boom": 85, "alt news": 82,
}


def publisher_reputation(name: str) -> int:
    n = (name or "").lower().strip()
    if n in PUBLISHER_REP:
        return PUBLISHER_REP[n]
    for k, v in PUBLISHER_REP.items():
        if k in n:
            return v
    return 55
