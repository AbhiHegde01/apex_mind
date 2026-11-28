"""Tech intelligence sources: GitHub, Hacker News, arXiv, Hugging Face, OSV (vulnerabilities). All free."""
from __future__ import annotations

import asyncio
import datetime as dt
import re

import httpx

from ..config import settings
from .web import SOURCES, client, fetch_feed


SPAM = re.compile(r"(crack|keygen|cheat|hack(s|er)?\b|free[- ]?(robux|vbucks|v-bucks)|executor|aimbot|spoofer|unlocker|activator|loader|mod[- ]?menu|fork$)", re.I)


def _looks_spam(it: dict) -> bool:
    desc = it.get("description") or ""
    if not desc or len(desc) < 15:
        return True
    return bool(SPAM.search(it["full_name"]) or SPAM.search(desc))


async def github_trending(languages: list[str], topics: list[str] | None = None, days: int = 7) -> list[dict]:
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    since_m = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    queries = [f"created:>{since} stars:>80"] + [f"created:>{since} stars:>30 language:{l}" for l in languages[:1]]
    queries += [f"created:>{since_m} stars:>20 topic:{t}" for t in (topics or [])[:4]]
    seen, names, out = set(), set(), []
    async with client() as c:
        for q in queries:
            try:
                r = await c.get(
                    "https://api.github.com/search/repositories",
                    params={"q": q, "sort": "stars", "order": "desc", "per_page": 15},
                    headers=headers,
                )
                if r.status_code != 200:
                    continue
                for it in r.json().get("items", []):
                    base = it["name"].lower()
                    if it["full_name"] in seen or base in names or it.get("fork") or _looks_spam(it):
                        continue
                    seen.add(it["full_name"])
                    names.add(base)
                    age = max(1, (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(it["created_at"].replace("Z", "+00:00"))).days)
                    out.append(
                        {
                            "source": "GitHub",
                            "title": it["full_name"],
                            "url": it["html_url"],
                            "text": it.get("description") or "",
                            "topics": it.get("topics", [])[:8],
                            "language": it.get("language"),
                            "signal": f"{it['stargazers_count']:,} stars in {age}d",
                            "signal_value": it["stargazers_count"] / age,
                        }
                    )
            except Exception:
                continue
    return out


async def hacker_news(limit: int = 30) -> list[dict]:
    try:
        async with client() as c:
            r = await c.get("https://hn.algolia.com/api/v1/search", params={"tags": "front_page", "hitsPerPage": limit})
            hits = r.json().get("hits", [])
    except Exception:
        return []
    return [
        {
            "source": "Hacker News",
            "title": h.get("title") or "",
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            "discussion": f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            "text": h.get("story_text") or "",
            "signal": f"{h.get('points', 0)} points, {h.get('num_comments', 0)} comments",
            "signal_value": (h.get("points") or 0) / 20,
        }
        for h in hits
        if h.get("title")
    ]


async def arxiv(per_cat: int = 12) -> list[dict]:
    out = []
    async with client(20) as c:
        for cat in SOURCES.get("arxiv_categories", []):
            try:
                items = await fetch_feed(c, f"https://rss.arxiv.org/rss/{cat}", per_cat)
            except Exception:
                items = []
            if not items:  # RSS is empty on weekends/holidays → use the Atom API (latest submissions)
                try:
                    items = await fetch_feed(
                        c, f"https://export.arxiv.org/api/query?search_query=cat:{cat}&sortBy=submittedDate&sortOrder=descending&max_results={per_cat}", per_cat
                    )
                except Exception:
                    continue
            for it in items:
                abstract = re.sub(r"^arXiv:\S+\s+Announce Type:\s*\w+\s*Abstract:\s*", "", it["summary"])
                out.append(
                    {
                        "source": f"arXiv {cat}",
                        "title": it["title"],
                        "url": it["url"],
                        "text": abstract[:600],
                        "signal": "new paper",
                        "signal_value": 1.0,
                    }
                )
    return out


async def huggingface(limit: int = 15) -> list[dict]:
    async with client() as c:
        for sort in ("trendingScore", "likes7d", "downloads"):
            try:
                r = await c.get("https://huggingface.co/api/models", params={"sort": sort, "limit": limit, "direction": -1})
                if r.status_code != 200:
                    continue
                data = r.json()
                if not data:
                    continue
                return [
                    {
                        "source": "Hugging Face",
                        "title": m.get("id") or m.get("modelId"),
                        "url": f"https://huggingface.co/{m.get('id') or m.get('modelId')}",
                        "text": f"{m.get('pipeline_tag') or 'model'}; tags: {', '.join((m.get('tags') or [])[:8])}",
                        "signal": f"{m.get('likes', 0):,} likes, {m.get('downloads', 0):,} downloads",
                        "signal_value": (m.get("likes") or 0) / 50,
                    }
                    for m in data
                ]
            except Exception:
                continue
    return []


async def tech_blogs(per_feed: int = 5) -> list[dict]:
    out = []
    async with client() as c:
        async def one(f):
            try:
                items = await fetch_feed(c, f["url"], per_feed)
            except Exception:
                return []
            return [
                {"source": f["name"], "title": i["title"], "url": i["url"], "text": i["summary"][:500], "signal": "official/editorial", "signal_value": 2.0}
                for i in items
            ]

        for res in await asyncio.gather(*(one(f) for f in SOURCES.get("tech_feeds", []))):
            out.extend(res)
    return out


# ------------------------------------------------------------------ dependency vulnerabilities

def parse_dependencies(text: str) -> list[dict]:
    """Accepts requirements.txt lines (pkg==1.2.3) and npm style (pkg@1.2.3 or "pkg": "^1.2.3")."""
    deps = []
    for raw in (text or "").splitlines():
        line = raw.split("#")[0].strip().strip(",")
        if not line:
            continue
        m = re.match(r'^"?(@?[A-Za-z0-9_.\-/]+)"?\s*:\s*"[\^~>=<]*([0-9][^"]*)"$', line)
        if m:
            deps.append({"name": m.group(1), "version": m.group(2), "ecosystem": "npm"})
            continue
        m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*==\s*([0-9][\w.\-]*)$", line)
        if m:
            deps.append({"name": re.sub(r"\[.*\]", "", m.group(1)), "version": m.group(2), "ecosystem": "PyPI"})
            continue
        m = re.match(r"^(@?[A-Za-z0-9_.\-/]+)@[\^~]?([0-9][\w.\-]*)$", line)
        if m:
            deps.append({"name": m.group(1), "version": m.group(2), "ecosystem": "npm"})
    return deps


async def osv_check(deps: list[dict]) -> list[dict]:
    if not deps:
        return []
    queries = [{"package": {"name": d["name"], "ecosystem": d["ecosystem"]}, "version": d["version"]} for d in deps]
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post("https://api.osv.dev/v1/querybatch", json={"queries": queries})
            r.raise_for_status()
            results = r.json().get("results", [])
            out = []
            for d, res in zip(deps, results):
                vulns = res.get("vulns") or []
                if not vulns:
                    continue
                details = []
                for v in vulns[:3]:
                    try:
                        vr = await c.get(f"https://api.osv.dev/v1/vulns/{v['id']}")
                        vd = vr.json()
                        fixed = None
                        for aff in vd.get("affected", []):
                            for rng in aff.get("ranges", []):
                                for ev in rng.get("events", []):
                                    if ev.get("fixed"):
                                        fixed = ev["fixed"]
                        details.append(
                            {
                                "id": v["id"],
                                "aliases": vd.get("aliases", [])[:3],
                                "summary": vd.get("summary") or (vd.get("details") or "")[:160],
                                "fixed_in": fixed,
                                "url": f"https://osv.dev/vulnerability/{v['id']}",
                            }
                        )
                    except Exception:
                        details.append({"id": v["id"], "summary": "", "url": f"https://osv.dev/vulnerability/{v['id']}"})
                out.append({**d, "vuln_count": len(vulns), "vulns": details})
            return out
    except Exception:
        return []
