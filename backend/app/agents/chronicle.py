"""Chronicle agent: long-term event memory + forecaster.

Links today's stories to ongoing Event Threads (e.g. "US–Iran tensions"), keeps a dated timeline, then reasons
about cause → effect to produce scenarios with likelihoods, triggers, impacts and personal actions. It also reviews
its own earlier scenarios against new developments (self-evaluation)."""
from __future__ import annotations

import asyncio
import time

from .. import db, textsim
from ..events import AgentCtx
from ..llm import llm

NAME = "chronicle"
THREAD_CATS = {"World", "India", "Markets", "Bengaluru", "Tech", "Science", "Weather"}


def _persist_stories(run_id: str, stories: list[dict]) -> None:
    rows = [
        (s["id"], run_id, time.time(), s["title"], s["url"], s["category"], db.dumps({k: v for k, v in s.items() if k != "text"}))
        for s in stories
    ]
    db.executemany(
        "INSERT OR REPLACE INTO stories(id, run_id, created_at, title, url, category, data) VALUES (?,?,?,?,?,?,?)", rows
    )


def _active_threads() -> list[dict]:
    return db.query(
        "SELECT * FROM event_threads WHERE updated_at > ? ORDER BY updated_at DESC LIMIT 60", (time.time() - 45 * 86400,)
    )


def _attach(thread_id: str, s: dict) -> None:
    db.execute(
        "INSERT OR IGNORE INTO thread_events(thread_id, story_id, ts, title, summary, url, source) VALUES (?,?,?,?,?,?,?)",
        (thread_id, s["id"], s["published"], s["title"], s["tldr"], s["url"], ", ".join(s["outlets"][:3])),
    )
    t = db.one("SELECT keywords FROM event_threads WHERE id=?", (thread_id,))
    kw = ((t or {}).get("keywords") or "").split(" || ")
    kw = (kw + [s["title"]])[-12:]
    db.execute("UPDATE event_threads SET keywords=?, updated_at=? WHERE id=?", (" || ".join(k for k in kw if k), time.time(), thread_id))


def _new_thread(title: str, s: dict) -> str:
    tid = db.new_id("t_")
    ents = s.get("entities", {})
    db.execute(
        "INSERT INTO event_threads(id, title, summary, keywords, entities, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
        (tid, title[:120], s["tldr"], s["title"], db.dumps(ents), "developing", time.time(), time.time()),
    )
    _attach(tid, s)
    return tid


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    stories = state.get("stories", [])
    await ctx.start("Linking today's stories to past events and forecasting what happens next")
    await asyncio.to_thread(_persist_stories, state["run_id"], stories)

    cands = [
        s for s in stories
        if s["credibility"] >= 40 and s["category"] in THREAD_CATS and (s.get("importance", 1) >= 3 or s["source_count"] >= 2)
    ][:30]
    threads = await asyncio.to_thread(_active_threads)
    await ctx.think(f"{len(cands)} significant stories; {len(threads)} active event threads in memory")

    touched: set[str] = set()
    assignments: dict[str, tuple[str, str]] = {}  # story_id -> (thread_id | 'new', title)

    # 1) similarity proposal
    thread_docs = [f"{t['title']} {t['keywords'] or ''}" for t in threads]
    proposals = {}
    for s in cands:
        doc = f"{s['title']} {s['tldr']}"
        sims = textsim.rank(doc, thread_docs) if thread_docs else []
        best = max(range(len(sims)), key=lambda i: sims[i]) if sims else None
        proposals[s["id"]] = (threads[best]["id"], sims[best]) if best is not None and sims[best] > 0.12 else (None, 0)

    # 2) LLM decides (better thread titles and fewer false links); else thresholds
    if llm.available and cands:
        tlist = "\n".join(f"{t['id']}: {t['title']}" for t in threads[:40]) or "(none yet)"
        slist = "\n".join(
            f"{s['id']}: {s['title']} | {s['tldr'][:160]} | suggested={proposals[s['id']][0] or 'none'}" for s in cands
        )
        data = await llm.json(
            f"""EXISTING EVENT THREADS (ongoing storylines):
{tlist}

TODAY'S STORIES:
{slist}

For each story decide whether it continues an existing thread (give its id), starts a NEW long-running storyline
worth tracking ("new" + a short neutral thread title like "US–Iran tensions" or "RBI rate cycle"), or is a one-off
not worth tracking ("skip"). Return JSON {{"assign":[{{"story":"id","thread":"thread id|new|skip","title":"title if new"}}]}}""",
            "You are the Chronicle agent: you maintain a timeline memory of world events.",
            max_tokens=2500,
        )
        if isinstance(data, dict):
            valid = {t["id"] for t in threads}
            for a in data.get("assign", []) or []:
                sid, th = str(a.get("story")), str(a.get("thread"))
                if th in valid or (th == "new" and a.get("title")):
                    assignments[sid] = (th, a.get("title") or "")
    if not assignments:
        for s in cands:
            tid, sim = proposals[s["id"]]
            if tid and sim > 0.3:
                assignments[s["id"]] = (tid, "")
            elif s.get("importance", 1) >= 4 or s["source_count"] >= 3:
                assignments[s["id"]] = ("new", s["title"][:90])

    by_id = {s["id"]: s for s in cands}
    new_count = 0
    new_titles: dict[str, str] = {}  # avoid duplicate new threads from the same batch
    for sid, (th, title) in assignments.items():
        s = by_id.get(sid)
        if not s:
            continue
        if th == "new":
            key = title.lower()
            if key in new_titles:
                th = new_titles[key]
                await asyncio.to_thread(_attach, th, s)
            else:
                th = await asyncio.to_thread(_new_thread, title, s)
                new_titles[key] = th
                new_count += 1
                await ctx.log(f"New storyline: {title}")
        else:
            await asyncio.to_thread(_attach, th, s)
            tt = next((t["title"] for t in threads if t["id"] == th), th)
            await ctx.log(f"Linked → '{tt}': {s['title'][:80]}")
        touched.add(th)
        s["thread_id"] = th
    await ctx.metric(threads_updated=len(touched), threads_new=new_count)

    # 3) Forecast for the most developed touched threads
    forecasts = []
    cards = []
    if llm.available and touched:
        rows = []
        for tid in touched:
            t = db.one("SELECT * FROM event_threads WHERE id=?", (tid,))
            evs = db.query("SELECT * FROM thread_events WHERE thread_id=? ORDER BY ts DESC LIMIT 10", (tid,))
            rows.append((t, evs))
        rows.sort(key=lambda r: -len(r[1]))
        rows = rows[:6]
        profile = state["profile"]
        hs = ", ".join(f"{h.get('name') or h['ticker']} ({h.get('sector') or ''})" for h in state["holdings"])
        user = (
            f"Lives in {profile.get('city')}, India; commutes by {profile.get('vehicle')}; holds {hs}; idle cash ₹{profile.get('idle_cash', 0):,}; "
            f"household: {', '.join(profile.get('household', []))}; works in tech."
        )

        async def forecast(t, evs):
            prev = db.one("SELECT data FROM forecasts WHERE thread_id=? ORDER BY created_at DESC LIMIT 1", (t["id"],))
            prev_sc = [sc.get("scenario") for sc in (db.loads(prev["data"], {}) if prev else {}).get("scenarios", [])]
            timeline = "\n".join(
                f"- {time.strftime('%d %b %Y', time.localtime(e['ts']))}: {e['title']} — {e['summary'][:200]}" for e in reversed(evs)
            )
            data = await llm.json(
                f"""EVENT THREAD: {t['title']}
TIMELINE (oldest → newest):
{timeline}

PREVIOUS SCENARIOS WE PREDICTED: {prev_sc or 'none'}
USER: {user}

Reason step by step about causes and second-order effects (geopolitics → commodities → markets → household/commute/career).
Return JSON:
{{"summary": "2-sentence state of play",
  "cause_effect": "one line chain like A → B → C",
  "scenarios": [{{"scenario": "...", "likelihood": 0.0-1.0, "horizon": "days|weeks|months", "triggers": ["what would confirm it"],
                 "impacts": [{{"area": "markets|household|commute|career|tech|safety", "detail": "...", "direction": "up|down|risk"}}]}}],
  "user_actions": [{{"action": "concrete thing the user can do", "why": "...", "urgency": 1-5}}],
  "previous_review": [{{"scenario": "...", "status": "happened|developing|not yet|unlikely now"}}]}}
Give 2-3 scenarios whose likelihoods are calibrated (not all high). Only suggest actions that are proportionate.""",
                "You are the Chronicle forecasting agent. Be calibrated, specific, and avoid fear-mongering.",
                max_tokens=1800,
            )
            if not isinstance(data, dict) or not data.get("scenarios"):
                return
            data["thread_id"] = t["id"]
            data["thread_title"] = t["title"]
            await asyncio.to_thread(
                db.execute,
                "INSERT INTO forecasts(thread_id, run_id, created_at, data) VALUES (?,?,?,?)",
                (t["id"], state["run_id"], time.time(), db.dumps(data)),
            )
            if data.get("summary"):
                await asyncio.to_thread(db.execute, "UPDATE event_threads SET summary=? WHERE id=?", (data["summary"], t["id"]))
            forecasts.append(data)
            top = max(data["scenarios"], key=lambda x: float(x.get("likelihood", 0) or 0))
            await ctx.think(f"{t['title']}: {data.get('cause_effect') or top.get('scenario')} (p={top.get('likelihood')})")
            for ua in data.get("user_actions", [])[:2]:
                try:
                    urg = int(ua.get("urgency", 2))
                except (TypeError, ValueError):
                    urg = 2
                if urg < 3 or float(top.get("likelihood", 0) or 0) < 0.35:
                    continue
                cards.append(
                    {
                        "id": db.new_id("c_"),
                        "type": "life",
                        "agent": NAME,
                        "action": "PREPARE",
                        "title": ua.get("action", "")[:120],
                        "summary": ua.get("why", ""),
                        "confidence": round(float(top.get("likelihood", 0.4)), 2),
                        "priority": min(5, urg),
                        "reasons": [data.get("cause_effect") or "", f"Scenario: {top.get('scenario')}"],
                        "evidence": [{"title": e["title"], "url": e["url"]} for e in evs[:3]],
                        "data": {"thread_id": t["id"], "thread": t["title"]},
                    }
                )

        await asyncio.gather(*(forecast(t, evs) for t, evs in rows))
    elif not llm.available:
        await ctx.think("Forecasting needs an LLM key — threads are still tracked, scenarios skipped")

    await ctx.metric(forecasts=len(forecasts))
    await ctx.done(f"{len(touched)} storylines updated ({new_count} new), {len(forecasts)} forecasts", forecasts=len(forecasts))
    return {"stories": stories, "forecasts": forecasts, "cards": cards}
