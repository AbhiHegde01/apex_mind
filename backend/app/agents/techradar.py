"""Tech Radar agent: software, AI/ML and developer-tool intelligence matched to the user's own stack & projects.

Collects GitHub trending repos, Hacker News front page, arXiv papers, Hugging Face trending models and official
engineering blogs; checks the user's dependencies for known vulnerabilities (OSV.dev); filters hype; then decides
ADOPT / TRY / WATCH / IGNORE (+ PATCH for vulnerable deps) and places items on a Thoughtworks-style radar."""
from __future__ import annotations

import asyncio

from .. import db, textsim
from ..events import AgentCtx
from ..llm import llm
from ..tools import tech as T

NAME = "techradar"
RING = {"ADOPT": "Adopt", "TRY": "Trial", "WATCH": "Assess", "IGNORE": "Hold"}
QUADRANTS = ["AI & Models", "Frameworks & Libraries", "Dev Tools & Platforms", "Security & Infra"]


GENERIC = {"ai", "agent", "agents", "system", "chatbot", "sql"}
STOP = {"and", "for", "the", "with", "of", "a", "to", "my", "student", "engineer", "college", "notes", "multi", "news", "decision", "engine", "design"}
TOPIC_MAP = {"llm": "llm", "agents": "ai-agents", "agentic": "ai-agents", "langgraph": "langgraph", "fastapi": "fastapi",
             "react": "react", "pytorch": "pytorch", "rag": "rag", "mlops": "mlops", "langchain": "langchain"}


def profile_keywords(tp: dict) -> list[str]:
    words = []
    for phrase in tp.get("skills", []) + tp.get("projects", []) + tp.get("learning_goals", []):
        for w in phrase.replace(":", " ").replace("/", " ").replace("&", " ").replace("-", " ").split():
            w = w.strip(".,()").lower()
            if len(w) >= 2 and w not in STOP and w not in words:
                words.append(w)
    for extra in ("rag", "llm", "agent", "ai"):
        if extra not in words and any(extra in w for w in words):
            words.append(extra)
    return words


def _quadrant(it: dict) -> str:
    txt = f"{it['title']} {it.get('text', '')} {' '.join(it.get('topics', []))} {it['source']}".lower()
    if any(w in txt for w in ("cve", "vulnerab", "security", "exploit", "kubernetes", "infra", "cloud", "aws", "docker", "breach")):
        return "Security & Infra"
    if it["source"].startswith(("arXiv", "Hugging Face")) or any(w in txt for w in ("llm", "model", "gpt", "diffusion", "transformer", "agent", "rag", "neural", "ai ")):
        return "AI & Models"
    if any(w in txt for w in ("framework", "library", "sdk", "react", "python", "rust", "typescript", "api")):
        return "Frameworks & Libraries"
    return "Dev Tools & Platforms"


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    tp = state.get("tech_profile", {})
    skills = tp.get("skills", [])
    await ctx.start("Scanning GitHub, Hacker News, arXiv, Hugging Face and engineering blogs for your stack")

    langs = [s for s in skills if s.lower() in {"python", "typescript", "javascript", "rust", "go", "java", "c++", "kotlin"}] or ["Python"]
    kws = profile_keywords(tp)
    topics = [TOPIC_MAP[k] for k in kws if k in TOPIC_MAP][:4]
    gh, hn, ax, hf, blogs = await asyncio.gather(
        T.github_trending(langs, topics), T.hacker_news(), T.arxiv(), T.huggingface(), T.tech_blogs()
    )
    for name, url, items in (
        ("GitHub trending", "https://github.com/trending", gh), ("Hacker News", "https://news.ycombinator.com", hn),
        ("arXiv", "https://arxiv.org/list/cs.AI/recent", ax), ("Hugging Face", "https://huggingface.co/models", hf),
        ("Engineering blogs", "https://huggingface.co/blog", blogs),
    ):
        await ctx.url(url, f"{name}: {len(items)} items", "api")
    items = gh + hn + ax + hf + blogs
    # Also the Tech stories from the main news pipeline
    for s in state.get("stories", []):
        if s["category"] == "Tech":
            items.append({"source": s["outlet"], "title": s["title"], "url": s["url"], "text": s["tldr"], "signal": f"{s['source_count']} outlets", "signal_value": s["source_count"], "credibility": s["credibility"]})
    await ctx.metric(tech_items=len(items))

    # Relevance to the user's profile: keyword hits (skills/projects/goals) + TF-IDF similarity
    profile_doc = " ".join(skills + tp.get("projects", []) + tp.get("learning_goals", []) + [tp.get("role", "")])
    docs = [f"{i['title']} {i.get('text', '')} {' '.join(i.get('topics', []))}" for i in items]
    sims = textsim.rank(profile_doc, docs) if items else []
    sig_sorted = sorted(i.get("signal_value", 0) for i in items)
    for it, doc, sv in zip(items, docs, sims):
        hits, stems = [], set()
        for k in kws:
            stem = k.rstrip("s").replace("agentic", "agent")
            if stem not in stems and textsim.contains_term(doc.replace("-", " "), k):
                stems.add(stem)
                hits.append(k)
        weight = sum(0.4 if h in GENERIC else 1.0 for h in hits)
        it["matched"] = hits[:5]
        it["relevance"] = round(min(1.0, weight / 3) * 0.7 + min(1.0, sv * 4) * 0.3, 3)
        # adoption percentile within its own pool so arXiv/HN/GitHub are comparable
        pct = sum(1 for v in sig_sorted if v <= it.get("signal_value", 0)) / max(1, len(sig_sorted))
        it["score"] = round(0.7 * it["relevance"] + 0.3 * pct, 3)
        it["quadrant"] = _quadrant(it)
    items.sort(key=lambda i: -i["score"])
    # keep source diversity in the top list
    top, per_src = [], {}
    for it in items:
        src = it["source"].split()[0]
        if per_src.get(src, 0) >= 8:
            continue
        per_src[src] = per_src.get(src, 0) + 1
        top.append(it)
        if len(top) >= 28:
            break

    # Dependency vulnerabilities
    deps = T.parse_dependencies(tp.get("dependencies", ""))
    vulns = await T.osv_check(deps)
    if deps:
        await ctx.url("https://osv.dev", f"Checked {len(deps)} dependencies → {len(vulns)} vulnerable", "api")

    skills_to_learn = []
    digest = ""
    if llm.available and top:
        listing = "\n".join(f"{i}. [{it['source']}] {it['title']} — {it.get('text', '')[:220]} ({it.get('signal', '')})" for i, it in enumerate(top))
        data = await llm.json(
            f"""USER TECH PROFILE: role={tp.get('role')}; skills={skills}; projects={tp.get('projects')}; goals={tp.get('learning_goals')}

ITEMS:
{listing}

For each item decide what THIS user should do:
- verdict: ADOPT (production-ready & clearly useful to their projects now), TRY (promising, prototype it this week),
  WATCH (interesting, not yet), IGNORE (irrelevant or hype)
- category: one of LLM/model, framework, dev tool, cloud/infra, security, research paper, industry news
- maturity: research | beta | production-ready
- what_it_is: one plain sentence
- why: one sentence tied to their projects/skills (concrete)
- how_to_use: one sentence on how they'd apply it in a project (or "")
- hype: true if claims are mostly marketing/benchmarks without independent evidence
Return JSON {{"items":[{{"index":n,"verdict":"...","category":"...","maturity":"...","what_it_is":"...","why":"...","how_to_use":"...","hype":false}}],
"skills_to_learn":[{{"skill":"...","why":"..."}}] (3 items, based on the trends above),
"digest":"3-sentence 'this week in software & AI' summary"}}""",
            "You are the Tech Radar agent. You help an engineer decide what's worth their time. Be ruthless about hype.",
            max_tokens=4000,
        )
        if isinstance(data, dict):
            for d in data.get("items", []) or []:
                try:
                    it = top[int(d["index"])]
                except (KeyError, IndexError, ValueError, TypeError):
                    continue
                v = str(d.get("verdict", "WATCH")).upper()
                it["verdict"] = v if v in RING else "WATCH"
                for k in ("category", "maturity", "what_it_is", "why", "how_to_use"):
                    it[k] = d.get(k, "")
                it["hype"] = bool(d.get("hype"))
                if it["hype"] and it["verdict"] in ("ADOPT", "TRY"):
                    it["verdict"] = "WATCH"
                    it["why"] = (it.get("why") or "") + " (downgraded: hype filter)"
            skills_to_learn = data.get("skills_to_learn", []) or []
            digest = data.get("digest", "")
    for it in top:
        if "verdict" not in it:
            r = it["relevance"]
            it["verdict"] = "TRY" if r >= 0.45 and it["score"] >= 0.5 else ("WATCH" if r >= 0.2 else "IGNORE")
            it.setdefault("what_it_is", it.get("text", "")[:160])
            m = ", ".join(it.get("matched", []))
            it.setdefault("why", (f"Matches your stack: {m}. " if m else "") + f"Adoption: {it.get('signal', '')}")
        it["ring"] = RING[it["verdict"]]
    if not skills_to_learn:
        topics: dict[str, int] = {}
        for it in top:
            for t in it.get("topics", []):
                topics[t] = topics.get(t, 0) + 1
        skills_to_learn = [{"skill": t, "why": f"Appears in {n} trending repos this week"} for t, n in sorted(topics.items(), key=lambda x: -x[1])[:3]]

    cards = []
    if vulns:
        total = sum(v["vuln_count"] for v in vulns)
        upgrades = []
        for v in vulns:
            fixed = next((x.get("fixed_in") for x in v["vulns"] if x.get("fixed_in")), None)
            v["fixed_in"] = fixed
            upgrades.append(f"{v['name']} {v['version']} → {fixed + '+' if fixed else 'latest'} ({v['vuln_count']} known)")
        worst = max(vulns, key=lambda v: v["vuln_count"])
        cards.append(
            {
                "id": db.new_id("c_"), "type": "tech", "agent": NAME, "action": "PATCH",
                "title": f"PATCH: {len(vulns)} of your dependencies have {total} known vulnerabilities",
                "summary": "Upgrade " + ", ".join(v["name"] for v in vulns[:5]),
                "confidence": 0.95, "priority": 5,
                "reasons": upgrades[:5] + [f"Worst: {worst['vulns'][0]['id']}: {worst['vulns'][0].get('summary') or ''}"[:150]],
                "evidence": [{"title": f"{v['name']}: {v['vulns'][0]['id']}", "url": v["vulns"][0]["url"]} for v in vulns[:4]],
                "data": {"packages": [v["name"] for v in vulns]},
            }
        )
    for it in [i for i in top if i["verdict"] in ("ADOPT", "TRY")][: 4 if llm.available else 2]:
        cards.append(
            {
                "id": db.new_id("c_"), "type": "tech", "agent": NAME, "action": it["verdict"],
                "title": f"{it['verdict']}: {it['title']}", "summary": it.get("what_it_is", "")[:180],
                "confidence": round(min(0.9, 0.5 + it["score"] / 2), 2), "priority": 3 if it["verdict"] == "TRY" else 4,
                "reasons": [r for r in (it.get("why"), it.get("how_to_use"), it.get("signal")) if r],
                "evidence": [{"title": f"{it['source']}: {it['title']}", "url": it["url"]}],
                "data": {"quadrant": it["quadrant"], "ring": it["ring"]},
            }
        )
    result = {
        "items": top,
        "vulnerabilities": vulns,
        "dependencies": deps,
        "skills_to_learn": skills_to_learn,
        "digest": digest,
        "quadrants": QUADRANTS,
    }
    counts = {}
    for it in top:
        counts[it["verdict"]] = counts.get(it["verdict"], 0) + 1
    await ctx.done(f"Radar: {counts}; {len(vulns)} vulnerable dependencies", verdicts=counts)
    return {"tech": result, "cards": cards}
