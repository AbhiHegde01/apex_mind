"""Scout agent: goes out to the internet — RSS feeds, targeted Google News searches, full-article extraction,
and (optionally) a live headless browser whose screenshots stream to Mission Control."""
from __future__ import annotations

import asyncio
import hashlib
import time

from ..config import settings
from ..events import AgentCtx
from ..tools import browser, web

NAME = "scout"


def _id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:14]


def _article(item: dict, feed_name: str, category: str) -> dict:
    domain = web.domain_of(item["url"])
    is_gn = domain == "news.google.com"
    outlet = item.get("publisher") or feed_name.split(" – ")[0]
    rep = web.publisher_reputation(outlet) if is_gn else web.reputation(domain)
    return {
        "id": _id(item["url"]),
        "title": item["title"],
        "url": item["url"],
        "domain": domain,
        "outlet": outlet,
        "feed": feed_name,
        "feed_category": category,
        "summary": item.get("summary", ""),
        "text": "",
        "published": item.get("published") or time.time(),
        "reputation": rep,
        "via_search": is_gn,
    }


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    profile, holdings = state["profile"], state["holdings"]
    await ctx.start("Scanning news sources across India, Bengaluru, world, markets, tech and sports")

    feeds = web.SOURCES["feeds"]
    articles: dict[str, dict] = {}
    cutoff = time.time() - 36 * 3600

    async with web.client(12) as c:
        async def pull(feed):
            try:
                items = await web.fetch_feed(c, feed["url"], 10)
                await ctx.url(feed["url"], f"{feed['name']} — {len(items)} items", "feed")
                return feed, items
            except Exception as e:
                await ctx.url(feed["url"], f"{feed['name']} — unreachable", "failed")
                return feed, []

        results = await asyncio.gather(*(pull(f) for f in feeds))
    for feed, items in results:
        for it in items:
            if not it["url"] or it["published"] < cutoff:
                continue
            a = _article(it, feed["name"], feed["category"])
            articles.setdefault(a["id"], a)
    await ctx.metric(feeds=len(feeds), headlines=len(articles))

    # Targeted searches driven by the user's context (this is what a plain scraper doesn't do)
    searches: list[tuple[str, str]] = []
    for h in holdings:
        searches.append((f'"{h.get("name") or h["ticker"].split(".")[0]}" share OR stock', "Markets"))
    city = profile.get("city") or "Bengaluru"
    searches.append((f"{city} traffic OR waterlogging OR road closure OR diversion", "Bengaluru"))
    searches.append(("IPO India subscription GMP", "Markets"))
    searches.append(("gold price India OR silver price India", "Markets"))
    await ctx.think(f"Planning {len(searches)} targeted searches from your profile: holdings, commute city, IPOs, gold/silver")

    async def search(q, cat):
        items = await web.google_news(q, limit=8, days=2)
        await ctx.url(f"https://news.google.com/search?q={q}", f"Search: {q} — {len(items)} results", "search")
        return [(_article(i, "Google News", cat), q) for i in items]

    for res in await asyncio.gather(*(search(q, cat) for q, cat in searches)):
        for a, q in res:
            a["search_query"] = q
            articles.setdefault(a["id"], a)
    await ctx.metric(headlines=len(articles))

    # Pick articles to read in full: round-robin across categories, skip search redirects
    by_cat: dict[str, list[dict]] = {}
    for a in sorted(articles.values(), key=lambda x: -x["published"]):
        if not a["via_search"]:
            by_cat.setdefault(a["feed_category"], []).append(a)
    picked: list[dict] = []
    while len(picked) < settings.max_extract and any(by_cat.values()):
        for cat in list(by_cat):
            if by_cat[cat] and len(picked) < settings.max_extract:
                picked.append(by_cat[cat].pop(0))

    async def shot(url, title, b64):
        await ctx.screenshot(url, b64, title)

    browser_task = asyncio.create_task(browser.screenshot_pages([p["url"] for p in picked[:6]], shot, max_pages=4))

    sem = asyncio.Semaphore(8)
    read_count = 0

    async with web.client(12) as c:
        async def read(a):
            nonlocal read_count
            async with sem:
                try:
                    text = await web.fetch_article(c, a["url"])
                except Exception:
                    text = ""
                if text and len(text) > 300:
                    a["text"] = text[:6000]
                    read_count += 1
                    words = len(text.split())
                    await ctx.url(a["url"], f"Read {words:,} words → {a['title'][:80]}", "read")
                else:
                    await ctx.url(a["url"], f"Paywall/blocked, using summary → {a['title'][:70]}", "skipped")

        await asyncio.gather(*(read(a) for a in picked))
    try:
        shots = await asyncio.wait_for(browser_task, timeout=90)
    except Exception:
        shots = 0
    await ctx.metric(articles_read=read_count, screenshots=shots)
    await ctx.done(f"Collected {len(articles)} headlines, read {read_count} full articles", headlines=len(articles), read=read_count)
    return {"raw_articles": list(articles.values())}
