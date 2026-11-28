"""Advisor agent: final decision layer. Collects every agent's Action Cards, runs a self-critique (rejects cards
without evidence or with weak confidence), ranks them, writes the 30-second summary, assembles the structured
daily brief and delivers it (UI + email)."""
from __future__ import annotations

import time
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .. import db
from ..events import AgentCtx
from ..llm import llm
from ..tools.mailer import send_email

NAME = "advisor"
ORDER = ["Bengaluru", "India", "World", "Markets", "Tech", "Science", "Sports", "Weather", "Entertainment", "Other"]
ACTION_RANK = {"SWITCH": 0, "EXIT": 0, "REVIEW": 0, "PATCH": 0, "TRIM": 1, "PREPARE": 1, "CAUTION": 1, "AVOID": 1,
               "ADD": 2, "APPLY": 2, "ADOPT": 2, "TRY": 3, "PLAN": 3, "HOLD+": 4, "WAIT": 4, "GO": 4, "HOLD": 5}

_env = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent.parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


def critique(cards: list[dict]) -> tuple[list[dict], list[str]]:
    kept, rejected, seen = [], [], set()
    for c in cards:
        if not c.get("evidence"):
            rejected.append(f"Rejected '{c['title']}': no evidence")
            continue
        if c.get("confidence", 0) < 0.35:
            rejected.append(f"Rejected '{c['title']}': confidence {c.get('confidence')} too low")
            continue
        key = c["title"].lower()[:60]
        if key in seen:
            rejected.append(f"Rejected duplicate '{c['title']}'")
            continue
        seen.add(key)
        kept.append(c)
    kept.sort(key=lambda c: (ACTION_RANK.get(c["action"], 3), -c.get("priority", 1), -c.get("confidence", 0)))
    return kept, rejected


def build_sections(stories: list[dict]) -> list[dict]:
    good = [s for s in stories if s["credibility"] >= 40]
    sections = []
    for cat in ORDER:
        items = [s for s in good if s["category"] == cat]
        items.sort(key=lambda s: -(s.get("importance", 1) * s["credibility"] / 100 + 0.3 * s["source_count"] + (0.8 if s.get("why_it_matters") else 0)))
        if items:
            sections.append({"category": cat, "stories": [_slim(s) for s in items[:7]]})
    return sections


def _slim(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "title", "url", "outlet", "outlets", "source_count", "category", "tldr", "key_points",
                                  "why_it_matters", "credibility", "cred_label", "cred_reasons", "sentiment", "importance",
                                  "published", "thread_id", "articles", "fact_checks")}


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    cards_in = state.get("cards", [])
    stories = state.get("stories", [])
    await ctx.start(f"Reviewing {len(cards_in)} proposed decisions from all agents")

    cards, rejected = critique(cards_in)
    for r in rejected:
        await ctx.think(r)
    await ctx.log(f"Self-critique kept {len(cards)} of {len(cards_in)} action cards")

    sections = build_sections(stories)
    flagged = [_slim(s) for s in sorted(stories, key=lambda s: s["credibility"]) if s["credibility"] < 40][:10]
    forecasts = state.get("forecasts", [])
    commute = state.get("commute") or {}
    wealth = state.get("wealth") or {}
    tech = state.get("tech") or {}

    headline = ""
    if llm.available:
        top_cards = "\n".join(f"- {c['title']}: {c['summary']}" for c in cards[:8])
        top_news = "\n".join(f"- [{s['category']}] {s['title']}" for sec in sections for s in sec["stories"][:2])
        try:
            headline = await llm.complete(
                f"""Write 'Today in 30 seconds' for {state['profile'].get('name')}: 3-4 short sentences, like a sharp
personal chief-of-staff. Lead with what they should DO today, then the 2 biggest news developments. No greetings, no fluff.

DECISIONS:
{top_cards}

TOP NEWS:
{top_news}""",
                "You are the Advisor agent of Apex Mind.",
                max_tokens=300,
            )
            headline = headline.strip()
        except Exception:
            headline = ""
    if not headline:
        seen_types, bits = set(), []
        for c in cards:
            if c["type"] not in seen_types:
                seen_types.add(c["type"])
                bits.append(c["title"])
            if len(bits) == 3:
                break
        lead = sections[0]["stories"][0]["title"] if sections and sections[0]["stories"] else ""
        headline = " · ".join(bits) + (f". Top story: {lead}" if lead else "")

    stats = {
        "headlines": len(state.get("raw_articles", [])),
        "articles_read": sum(1 for a in state.get("raw_articles", []) if a.get("text")),
        "stories": len(stories),
        "verified": sum(1 for s in stories if s["credibility"] >= 75),
        "flagged": sum(1 for s in stories if s["credibility"] < 40),
        "outlets": len({o for s in stories for o in s["outlets"]}),
        "threads": len({s.get("thread_id") for s in stories if s.get("thread_id")}),
        "forecasts": len(forecasts),
        "decisions": len(cards),
        "rejected": len(rejected),
        "llm_calls": llm.calls,
        "llm_cache_hits": llm.cache_hits,
        "llm": llm.last_provider or ("rule-based" if not llm.available else ""),
    }
    brief = {
        "run_id": state["run_id"],
        "generated_at": time.time(),
        "user": state["profile"].get("name"),
        "headline": headline,
        "cards": cards,
        "rejected": rejected,
        "sections": sections,
        "flagged": flagged,
        "developing": [
            {"thread_id": f["thread_id"], "title": f["thread_title"], "summary": f.get("summary"), "cause_effect": f.get("cause_effect"),
             "top": max(f["scenarios"], key=lambda x: float(x.get("likelihood", 0) or 0))}
            for f in forecasts
        ],
        "weather": {**(commute.get("daily") or {}), "aqi": commute.get("aqi")},
        "markets": wealth.get("macro", {}),
        "tech_digest": tech.get("digest", ""),
        "skills_to_learn": tech.get("skills_to_learn", []),
        "stats": stats,
        "disclaimer": "Educational decision support — not SEBI-registered investment advice.",
    }
    await ctx.metric(decisions=len(cards))

    email_status = None
    if state.get("send_email"):
        tpl = _env.get_template("brief.html")
        html = tpl.render(b=brief, date=time.strftime("%A, %d %B %Y"))
        text = headline + "\n\n" + "\n".join(f"- {c['title']}" for c in cards)
        subject = f"Apex Mind · {time.strftime('%d %b')} · " + (cards[0]["title"] if cards else "Your daily brief")
        ok, msg = await send_email(state["profile"].get("email", ""), subject[:140], html, text)
        email_status = {"sent": ok, "message": msg}
        if ok:
            await ctx.log(f"📧 Daily brief emailed — {msg}")
        else:
            await ctx.error(f"Email not sent: {msg}")
    brief["email"] = email_status
    await ctx.done(f"Brief ready: {len(cards)} decisions, {sum(len(s['stories']) for s in sections)} curated stories")
    return {"brief": brief}
