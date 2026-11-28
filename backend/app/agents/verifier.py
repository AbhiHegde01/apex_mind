"""Verifier agent: credibility score 0-100 per story = source reputation + independent corroboration
+ fact-check databases + clickbait detection + LLM red-flag review. Also verifies arbitrary claims on demand."""
from __future__ import annotations

import asyncio

from .. import textsim
from ..events import AgentCtx
from ..llm import llm
from ..tools import factcheck, web

NAME = "verifier"


def label(score: float) -> str:
    if score >= 75:
        return "Verified"
    if score >= 55:
        return "Likely true"
    if score >= 40:
        return "Unverified"
    return "Likely false"


def base_score(rep: float, source_count: int, clickbait: float) -> float:
    corroboration = min(1.0, (source_count - 1) / 3)
    return 0.5 * rep + 30 * corroboration + 20 - 25 * clickbait


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    stories = state.get("stories", [])
    await ctx.start(f"Fact-checking {len(stories)} stories: reputation × corroboration × fact-check DBs × red flags")

    suspicious = []
    for s in stories:
        reps = sorted((a["reputation"] for a in s["articles"]), reverse=True)[:3]
        rep = sum(reps) / len(reps) if reps else 55
        cb, hits = factcheck.clickbait_score(s["title"], s["text"])
        score = base_score(rep, s["source_count"], cb)
        reasons = [f"Source reputation {rep:.0f}/100", f"{s['source_count']} independent outlet(s)"]
        if hits:
            reasons.append("Sensational language: " + ", ".join(hits[:3]))
        s["credibility"] = score
        s["cred_reasons"] = reasons
        s["fact_checks"] = []
        if s["source_count"] == 1 and (rep < 70 or cb > 0):
            suspicious.append(s)

    # Fact-check database lookups for suspicious or high-impact single-source claims
    fc_targets = suspicious[:10] + [s for s in stories if s["source_count"] == 1 and s.get("importance", 1) >= 4][:5]
    if fc_targets:
        await ctx.log(f"Looking up {len(fc_targets)} claims in fact-check databases")

        async def fc(s):
            res = await factcheck.google_factcheck(s["title"])
            matched = [r for r in res if textsim.rank(s["title"], [r["claim"]])[0] > 0.25]
            if matched:
                s["fact_checks"] = matched
                if any(r["verdict"] == "false" for r in matched):
                    s["credibility"] -= 40
                    s["cred_reasons"].append(f"Debunked by {matched[0]['publisher']}: '{matched[0]['rating']}'")
                    await ctx.url(matched[0]["url"], f"Fact-check match: {matched[0]['rating']}", "factcheck")

        await asyncio.gather(*(fc(s) for s in fc_targets))

    # LLM red-flag review on the suspicious ones, using the rest of today's headlines as context
    if llm.available and suspicious:
        context_heads = "\n".join(f"- {s['title']} ({', '.join(s['outlets'][:2])})" for s in stories if s["source_count"] >= 2)[:3500]
        items = "\n".join(f"{i}. [{s['outlet']}] {s['title']} — {s['tldr'][:200]}" for i, s in enumerate(suspicious[:15]))
        prompt = f"""You are a professional fact-checker. Today's well-corroborated headlines:
{context_heads}

Assess each single-source claim below for plausibility. Look for: contradiction with corroborated news, unverifiable
anonymous claims, sensationalism, satire, impossible numbers, misleading framing.
Return JSON {{"items":[{{"index": n, "adjust": integer between -25 and 10, "red_flags": ["..."], "note": "short reason"}}]}}

CLAIMS:
{items}"""
        data = await llm.json(prompt, "You are the Verifier agent of Apex Mind.", max_tokens=1500)
        if isinstance(data, dict):
            for it in data.get("items", []) or []:
                try:
                    s = suspicious[int(it["index"])]
                    adj = max(-25, min(10, int(it.get("adjust", 0))))
                except (KeyError, IndexError, ValueError, TypeError):
                    continue
                s["credibility"] += adj
                if it.get("note"):
                    s["cred_reasons"].append("Reviewer: " + str(it["note"])[:160])
        await ctx.log(f"LLM red-flag review completed on {min(15, len(suspicious))} single-source claims")

    flagged = 0
    for s in stories:
        s["credibility"] = int(max(0, min(100, round(s["credibility"]))))
        s["cred_label"] = label(s["credibility"])
        if s["credibility"] < 40:
            flagged += 1
    verified = sum(1 for s in stories if s["credibility"] >= 75)
    await ctx.metric(verified=verified, flagged_fake=flagged)
    await ctx.done(f"{verified} verified, {flagged} flagged as likely false/misleading", verified=verified, flagged=flagged)
    return {"stories": stories}


async def verify_claim(claim: str) -> dict:
    """On-demand claim check (used by the Fact Check page and chat). Searches the live web for corroboration."""
    results = await web.google_news(claim, limit=15, days=30)
    sims = textsim.rank(claim, [r["title"] for r in results]) if results else []
    related = [
        {**r, "similarity": round(sv, 2), "reputation": web.publisher_reputation(r["publisher"])}
        for r, sv in zip(results, sims)
        if sv > 0.18
    ]
    related.sort(key=lambda r: (-r["similarity"], -r["reputation"]))
    reputable = {r["publisher"] for r in related if r["reputation"] >= 75}
    fcs = await factcheck.google_factcheck(claim)
    cb, hits = factcheck.clickbait_score(claim)
    rep = max([r["reputation"] for r in related], default=40)
    score = base_score(rep, max(1, len(reputable)), cb)
    if not related:
        score -= 15
    reasons = [
        f"{len(related)} related reports found on the web; {len(reputable)} from reputable outlets",
    ]
    if hits:
        reasons.append("Sensational language: " + ", ".join(hits[:3]))
    false_fc = [f for f in fcs if f["verdict"] == "false"]
    if false_fc:
        score -= 40
        reasons.append(f"Debunked by {false_fc[0]['publisher']}: '{false_fc[0]['rating']}'")
    verdict_note = ""
    if llm.available:
        evidence = "\n".join(f"- [{r['publisher']}] {r['title']}" for r in related[:10]) or "(no related coverage found)"
        fc_txt = "\n".join(f"- {f['publisher']} rated '{f['rating']}': {f['claim']}" for f in fcs[:5]) or "(none)"
        data = await llm.json(
            f"""CLAIM: {claim}

WEB COVERAGE:
{evidence}

FACT-CHECKS:
{fc_txt}

Judge the claim using ONLY this evidence. Return JSON {{"adjust": integer -30..15, "verdict": "supported|unsupported|contradicted|satire|unclear", "explanation": "2 sentences"}}""",
            "You are a careful fact-checker.",
            max_tokens=500,
        )
        if isinstance(data, dict):
            try:
                score += max(-30, min(15, int(data.get("adjust", 0))))
            except (TypeError, ValueError):
                pass
            verdict_note = data.get("explanation", "")
            if data.get("verdict"):
                reasons.append(f"Evidence review: {data['verdict']}")
    score = int(max(0, min(100, round(score))))
    return {
        "claim": claim,
        "credibility": score,
        "label": label(score),
        "reasons": reasons,
        "explanation": verdict_note,
        "evidence": related[:8],
        "fact_checks": fcs,
    }
