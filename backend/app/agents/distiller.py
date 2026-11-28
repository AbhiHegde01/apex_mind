"""Distiller agent: dedupes and clusters articles into stories, classifies them, writes a no-fluff TL;DR,
key facts, entities, sentiment, importance and 'why it matters to you'."""
from __future__ import annotations

import asyncio
import hashlib
import re

from .. import textsim
from ..events import AgentCtx
from ..llm import llm

NAME = "distiller"
CATEGORIES = ["World", "India", "Bengaluru", "Markets", "Tech", "Sports", "Science", "Weather", "Entertainment", "Other"]
MAX_STORIES = 110
LLM_STORIES = 72
BATCH = 12

POS = {"surge", "jump", "rally", "gain", "gains", "rise", "rises", "record", "profit", "growth", "beat", "beats", "upgrade",
       "wins", "win", "boost", "soars", "approval", "approved", "strong", "high", "expands", "deal", "bullish", "recovers"}
NEG = {"fall", "falls", "drop", "drops", "plunge", "crash", "loss", "losses", "decline", "slump", "downgrade", "probe",
       "penalty", "fraud", "raid", "war", "attack", "strike", "ban", "cuts", "weak", "miss", "misses", "bearish", "tension",
       "killed", "dead", "flood", "default", "resigns", "sanctions", "tariff", "tariffs", "layoffs", "outage", "slashes"}


def lexicon_sentiment(text: str) -> float:
    words = re.findall(r"[a-z]+", (text or "").lower())
    p = sum(w in POS for w in words)
    n = sum(w in NEG for w in words)
    return 0.0 if p + n == 0 else round((p - n) / (p + n), 2)


def first_sentences(text: str, n: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return " ".join(parts[:n])[:400]


def balanced_select(stories: list[dict], limit: int) -> list[dict]:
    """Multi-source stories first, then round-robin across categories and outlets so no single
    publisher or section dominates the brief."""
    multi = sorted([s for s in stories if s["source_count"] >= 2], key=lambda s: (-s["source_count"], -s["published"]))
    singles = [s for s in stories if s["source_count"] < 2]
    buckets: dict[str, dict[str, list[dict]]] = {}
    for s in sorted(singles, key=lambda s: -s["published"]):
        buckets.setdefault(s["category"], {}).setdefault(s["outlet"], []).append(s)
    out = multi[:limit]
    while len(out) < limit and buckets:
        for cat in list(buckets):
            outlets = buckets[cat]
            first = next(iter(outlets))
            out.append(outlets[first].pop(0))
            # rotate: this outlet goes to the back of the queue; drop exhausted outlets/categories
            lst = outlets.pop(first)
            if lst:
                outlets[first] = lst
            if not outlets:
                del buckets[cat]
            if len(out) >= limit:
                break
    return out


def _profile_brief(profile: dict, holdings: list[dict], tech: dict) -> str:
    hs = ", ".join(f"{h.get('name') or h['ticker']}" for h in holdings) or "none"
    return (
        f"User lives in {profile.get('city')}, commutes by {profile.get('vehicle')} via {', '.join(profile.get('route_landmarks', [])[:6])}. "
        f"Holds: {hs}. Idle cash ₹{profile.get('idle_cash', 0):,}. Risk profile: {profile.get('risk_profile')}. "
        f"Interests: {', '.join(profile.get('interests', []))}. Household: {', '.join(profile.get('household', []))}. "
        f"Tech skills: {', '.join(tech.get('skills', [])[:8])}."
    )


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    raw = state.get("raw_articles", [])
    await ctx.start(f"Structuring {len(raw)} raw articles: dedupe → cluster → classify → summarise")

    texts = [f"{a['title']} {a['summary'][:150]}" for a in raw]
    groups = await asyncio.to_thread(textsim.cluster, texts, 0.28)
    stories = []
    for g in groups:
        arts = [raw[i] for i in g]
        arts.sort(key=lambda a: (-(len(a["text"]) > 0), -a["reputation"]))
        p = arts[0]
        outlets = sorted({a["outlet"] for a in arts})
        cats = [a["feed_category"] for a in arts]
        sid = hashlib.sha1(p["url"].encode()).hexdigest()[:14]
        stories.append(
            {
                "id": sid,
                "title": p["title"],
                "url": p["url"],
                "outlet": p["outlet"],
                "published": max(a["published"] for a in arts),
                "category": max(set(cats), key=cats.count),
                "articles": [{"title": a["title"], "url": a["url"], "outlet": a["outlet"], "reputation": a["reputation"]} for a in arts[:8]],
                "outlets": outlets,
                "source_count": len(outlets),
                "reputation": max(a["reputation"] for a in arts),
                "text": p["text"] or p["summary"],
                "summary": p["summary"],
                "full_text": bool(p["text"]),
                "search_query": next((a.get("search_query") for a in arts if a.get("search_query")), None),
            }
        )
    dup = len(raw) - len(stories)
    await ctx.log(f"Removed {dup} duplicate articles — {len(stories)} unique stories remain")
    await ctx.metric(unique_stories=len(stories), duplicates_removed=dup)

    stories = balanced_select(stories, MAX_STORIES)

    # Fallback enrichment for everyone first
    for s in stories:
        s["tldr"] = first_sentences(s["summary"] or s["text"]) or s["title"]
        s["key_points"] = []
        s["entities"] = {"companies": [], "places": [], "people": []}
        s["sentiment"] = lexicon_sentiment(s["title"] + " " + s["summary"])
        s["importance"] = min(5, 1 + s["source_count"])
        s["why_it_matters"] = ""

    if llm.available:
        profile_txt = _profile_brief(state["profile"], state["holdings"], state.get("tech_profile", {}))
        system = (
            "You are the Distiller agent of Apex Mind, a personal news intelligence engine. You remove fluff and keep only "
            "facts. Never invent facts not in the text."
        )
        top = stories[:LLM_STORIES]
        batches = [top[i : i + BATCH] for i in range(0, len(top), BATCH)]

        async def do_batch(bi: int, batch: list[dict]):
            items = "\n\n".join(
                f"ID: {s['id']}\nTITLE: {s['title']}\nSOURCES: {', '.join(s['outlets'][:5])}\nTEXT: {(s['text'] or s['summary'])[:900]}"
                for s in batch
            )
            prompt = f"""USER CONTEXT: {profile_txt}

For each story below return an object with:
- id (same as given)
- category: one of {CATEGORIES}
- tldr: max 2 crisp sentences, facts only, no filler
- key_points: 2-4 short factual bullet strings (numbers, names, dates)
- entities: {{"companies": [...], "places": [...], "people": [...]}}
- sentiment: number -1 (very negative) to 1 (very positive) for the people/markets affected
- importance: 1-5 (5 = major national/global impact)
- why_it_matters: one short sentence on why THIS user should care, or "" if irrelevant to them

Return JSON: {{"items": [ ... ]}}

STORIES:
{items}"""
            data = await llm.json(prompt, system, max_tokens=3500)
            got = 0
            if isinstance(data, dict):
                by_id = {s["id"]: s for s in batch}
                for it in data.get("items", []) or []:
                    s = by_id.get(str(it.get("id")))
                    if not s:
                        continue
                    got += 1
                    if it.get("category") in CATEGORIES:
                        s["category"] = it["category"]
                    s["tldr"] = it.get("tldr") or s["tldr"]
                    s["key_points"] = [str(k) for k in (it.get("key_points") or [])][:4]
                    ent = it.get("entities") or {}
                    s["entities"] = {k: [str(x) for x in (ent.get(k) or [])][:8] for k in ("companies", "places", "people")}
                    try:
                        s["sentiment"] = max(-1.0, min(1.0, float(it.get("sentiment", s["sentiment"]))))
                        s["importance"] = int(max(1, min(5, int(it.get("importance", s["importance"])))))
                    except (TypeError, ValueError):
                        pass
                    s["why_it_matters"] = it.get("why_it_matters") or ""
            await ctx.log(f"Batch {bi + 1}/{len(batches)}: summarised {got} stories")

        await asyncio.gather(*(do_batch(i, b) for i, b in enumerate(batches)))
    else:
        await ctx.think("No LLM key configured — using extractive summaries and lexicon sentiment")

    counts: dict[str, int] = {}
    for s in stories:
        counts[s["category"]] = counts.get(s["category"], 0) + 1
    await ctx.metric(categories=counts)
    await ctx.done(f"{len(stories)} structured stories across {len(counts)} categories", categories=counts)
    return {"stories": stories}
