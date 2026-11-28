"""Conversational agent: plans which tools/agents to call for a question, executes them (streaming each step),
then answers with citations grounded in the tool results."""
from __future__ import annotations

import asyncio
import re
import time
from typing import AsyncIterator

from . import db, textsim
from .agents import commute as commute_agent
from .agents.verifier import verify_claim
from .llm import llm
from .tools import market, web

TOOLS = {
    "search_news": "Search today's verified stories and the live web for a topic. args: {query}",
    "portfolio": "Latest decisions for the user's holdings, market snapshot, IPO verdicts and idle-cash plan. args: {}",
    "quote": "Live price + technicals for one instrument (NSE tickers end with .NS; gold GC=F, silver SI=F, Nifty ^NSEI). args: {symbol}",
    "commute": "Run the commute agent now: weather/traffic/closures on the user's route. args: {}",
    "threads": "Ongoing event storylines with forecasts and what may happen next. args: {query}",
    "tech": "Tech radar: new AI/ML/dev tools relevant to the user, vulnerable dependencies, skills to learn. args: {query}",
    "verify": "Fact-check a claim or forwarded message against the live web and fact-check databases. args: {claim}",
    "brief": "Today's brief: the 30-second summary and top action cards. args: {}",
}


def _route_fallback(msg: str) -> list[dict]:
    m = msg.lower()
    plan = []
    if any(w in m for w in ("true", "fake", "real?", "verify", "fact", "forward", "rumour", "rumor", "hoax")):
        plan.append({"name": "verify", "args": {"claim": msg}})
    if any(w in m for w in ("commute", "bike", "rain", "traffic", "route", "cab", "office")):
        plan.append({"name": "commute", "args": {}})
    if any(w in m for w in ("portfolio", "holding", "stock", "invest", "ipo", "gold", "silver", "buy", "sell", "lakh", "money", "share")):
        plan.append({"name": "portfolio", "args": {}})
    if any(w in m for w in ("tech", "ai ", "tool", "framework", "library", "github", "learn", "model", "cve", "dependency")):
        plan.append({"name": "tech", "args": {"query": msg}})
    if any(w in m for w in ("war", "happen", "next", "predict", "forecast", "impact", "tension")):
        plan.append({"name": "threads", "args": {"query": msg}})
    if not plan or any(w in m for w in ("news", "latest", "update", "what's", "whats")):
        plan.append({"name": "search_news", "args": {"query": msg}})
    return plan[:4]


async def _tool(name: str, args: dict) -> tuple[str, list[dict]]:
    """Returns (context text, sources)."""
    if name == "search_news":
        q = args.get("query", "")
        rows = await asyncio.to_thread(db.query, "SELECT data FROM stories WHERE created_at > ? ORDER BY created_at DESC LIMIT 400", (time.time() - 3 * 86400,))
        stories = [db.loads(r["data"], {}) for r in rows]
        sims = textsim.rank(q, [f"{s.get('title')} {s.get('tldr')}" for s in stories]) if stories else []
        top = [s for s, v in sorted(zip(stories, sims), key=lambda x: -x[1]) if v > 0.05][:6]
        live = await web.google_news(q, limit=6, days=3)
        ctx = "\n".join(f"- [{s.get('outlet')}, credibility {s.get('credibility')}] {s.get('title')}: {s.get('tldr')}" for s in top)
        ctx += "\n" + "\n".join(f"- [LIVE {i['publisher']}] {i['title']}" for i in live)
        src = [{"title": s.get("title"), "url": s.get("url")} for s in top] + [{"title": i["title"], "url": i["url"]} for i in live]
        return ctx, src
    if name == "portfolio":
        w = await asyncio.to_thread(db.latest_output, "wealth") or {}
        lines = [
            f"- {h['name']} ({h['ticker']}): {h['action']} conf {h['confidence']}, price {h['price']}, P/L {h['pnl_pct']}%, scores {h['scores']}, reasons {h['reasons'][:2]}, flags {[f['signal'] for f in h['compliance_flags']]}"
            for h in w.get("holdings", [])
        ]
        lines.append(f"Market: { {v['name']: (v.get('price'), v.get('ret_1m'), v.get('trend')) for v in (w.get('macro') or {}).values()} }")
        lines.append(f"IPOs: {w.get('ipos')}")
        lines.append(f"Idle cash plan: {w.get('cash_plan')}")
        return "\n".join(lines) or "No portfolio analysis yet — run the agents first.", [e for h in w.get("holdings", []) for e in h.get("evidence", [])[:1]]
    if name == "quote":
        sym = args.get("symbol", "^NSEI")
        q = await market.quote(sym)
        q.pop("spark", None)
        return f"{sym}: {q}", [{"title": f"Yahoo Finance {sym}", "url": f"https://finance.yahoo.com/quote/{sym}"}]
    if name == "commute":
        state = {"run_id": "chat", "profile": await asyncio.to_thread(db.get_profile), "stories": []}
        rows = await asyncio.to_thread(db.query, "SELECT data FROM stories WHERE category='Bengaluru' AND created_at > ? LIMIT 80", (time.time() - 86400,))
        state["stories"] = [db.loads(r["data"], {}) | {"summary": ""} for r in rows]
        res = (await commute_agent.run(state))["commute"]
        c = res["card"]
        return f"{c['title']} ({c['confidence']}). {c['summary']}. Reasons: {c['reasons']}", c["evidence"]
    if name == "threads":
        q = args.get("query", "")
        threads = await asyncio.to_thread(db.query, "SELECT * FROM event_threads ORDER BY updated_at DESC LIMIT 40")
        sims = textsim.rank(q, [f"{t['title']} {t['keywords']}" for t in threads]) if threads else []
        top = [t for t, v in sorted(zip(threads, sims), key=lambda x: -x[1])][:3]
        out, src = [], []
        for t in top:
            f = await asyncio.to_thread(db.one, "SELECT data FROM forecasts WHERE thread_id=? ORDER BY created_at DESC LIMIT 1", (t["id"],))
            fd = db.loads(f["data"], {}) if f else {}
            evs = await asyncio.to_thread(db.query, "SELECT title, url, ts FROM thread_events WHERE thread_id=? ORDER BY ts DESC LIMIT 4", (t["id"],))
            out.append(f"THREAD {t['title']}: {t['summary']}\n  cause→effect: {fd.get('cause_effect')}\n  scenarios: {[(s.get('scenario'), s.get('likelihood')) for s in fd.get('scenarios', [])]}\n  recent: {[e['title'] for e in evs]}")
            src += [{"title": e["title"], "url": e["url"]} for e in evs[:2]]
        return "\n".join(out) or "No storylines tracked yet.", src
    if name == "tech":
        t = await asyncio.to_thread(db.latest_output, "tech") or {}
        q = args.get("query", "")
        items = t.get("items", [])
        sims = textsim.rank(q, [f"{i['title']} {i.get('what_it_is', '')} {i.get('text', '')}" for i in items]) if items else []
        ranked = [i for i, _ in sorted(zip(items, sims), key=lambda x: -x[1])][:8]
        ctx = "\n".join(f"- {i['verdict']}: {i['title']} ({i['source']}) — {i.get('what_it_is', '')} | why: {i.get('why', '')}" for i in ranked)
        ctx += f"\nVulnerable deps: {[(v['name'], v['version'], v['vuln_count']) for v in t.get('vulnerabilities', [])]}"
        ctx += f"\nSkills to learn: {t.get('skills_to_learn')}\nDigest: {t.get('digest')}"
        return ctx, [{"title": i["title"], "url": i["url"]} for i in ranked[:4]]
    if name == "verify":
        r = await verify_claim(args.get("claim", ""))
        return (
            f"Claim credibility {r['credibility']}/100 ({r['label']}). Reasons: {r['reasons']}. {r['explanation']}\nEvidence: {[e['publisher'] + ': ' + e['title'] for e in r['evidence'][:5]]}",
            [{"title": e["title"], "url": e["url"]} for e in r["evidence"][:4]] + [{"title": f["publisher"] + " fact-check", "url": f["url"]} for f in r["fact_checks"][:2]],
        )
    if name == "brief":
        b = await asyncio.to_thread(db.latest_output, "brief") or {}
        return f"{b.get('headline')}\nCards: {[c['title'] for c in b.get('cards', [])[:8]]}", []
    return "unknown tool", []


async def chat_stream(message: str, history: list[dict]) -> AsyncIterator[dict]:
    profile = await asyncio.to_thread(db.get_profile)
    yield {"type": "status", "text": "Planning which agents to consult…"}
    plan = None
    if llm.available:
        tools_txt = "\n".join(f"- {k}: {v}" for k, v in TOOLS.items())
        hist = "\n".join(f"{h['role']}: {h['content'][:300]}" for h in history[-6:])
        data = await llm.json(
            f"""TOOLS:
{tools_txt}

CONVERSATION SO FAR:
{hist}

USER: {message}

Pick 1-4 tools needed to answer well (always prefer grounding in data). Return JSON {{"tools":[{{"name":"...","args":{{}}}}]}}""",
            "You are the Orchestrator of Apex Mind, a personal decision-intelligence agent.",
            max_tokens=400,
        )
        if isinstance(data, dict):
            plan = [t for t in data.get("tools", []) if t.get("name") in TOOLS][:4]
    if not plan:
        plan = _route_fallback(message)

    contexts, sources = [], []
    for step in plan:
        yield {"type": "tool", "name": step["name"], "args": step.get("args", {}), "status": "running"}
        try:
            text, src = await _tool(step["name"], step.get("args") or {})
        except Exception as e:
            text, src = f"(tool failed: {e})", []
        contexts.append(f"### {step['name']}\n{text}")
        sources += [s for s in src if s.get("url")]
        yield {"type": "tool", "name": step["name"], "status": "done", "preview": text[:220]}

    # dedupe sources
    seen, uniq = set(), []
    for s in sources:
        if s["url"] not in seen:
            seen.add(s["url"])
            uniq.append(s)
    uniq = uniq[:10]
    src_txt = "\n".join(f"[{i + 1}] {s['title']}" for i, s in enumerate(uniq))

    if llm.available:
        hist = "\n".join(f"{h['role']}: {h['content'][:500]}" for h in history[-6:])
        try:
            answer = await llm.complete(
                f"""USER PROFILE: {db.dumps({k: profile.get(k) for k in ('name', 'city', 'vehicle', 'risk_profile', 'idle_cash', 'interests')})}
CONVERSATION: {hist}

TOOL RESULTS:
{chr(10).join(contexts)}

SOURCES:
{src_txt}

USER QUESTION: {message}

Answer like a sharp, honest personal advisor (Jarvis-style, concise). Give a clear recommendation or decision first, then
2-4 bullet reasons grounded in the tool results, citing sources as [n]. If data is missing, say so. For money questions
end with one line: "Educational decision support, not SEBI-registered advice." Use markdown.""",
                "You are Apex Mind. Never invent facts beyond the tool results.",
                max_tokens=900,
                use_cache=False,
            )
        except Exception as e:
            answer = f"LLM unavailable ({e}). Raw findings:\n\n" + "\n\n".join(contexts)
    else:
        answer = "**Rule-based mode** (add a free Gemini/Groq key in `backend/.env` for conversational answers).\n\n" + "\n\n".join(
            re.sub(r"^### ", "#### ", c, flags=re.M) for c in contexts
        )
    yield {"type": "answer", "text": answer, "sources": uniq}
