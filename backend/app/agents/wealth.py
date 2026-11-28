"""Wealth agent: monitors the user's holdings and market opportunities, and *decides*.

Per holding: price/technicals, credibility-weighted news sentiment, compliance & governance red flags (SEBI, ED,
auditor exits, pledging, surveillance lists, NSE announcements) and Chronicle forecast impact -> rule-based
signal score -> ADD / HOLD / TRIM / EXIT / REVIEW. The LLM only explains the decision, it never picks it.
Opportunities: IPOs, gold/silver/Nifty trends and an idle-cash allocation plan for the user's risk profile."""
from __future__ import annotations

import asyncio
import re

from .. import db, textsim
from ..events import AgentCtx
from ..llm import llm
from ..tools import market, web

NAME = "wealth"
DISCLAIMER = "Educational decision support — not SEBI-registered investment advice. Verify before acting."

SEVERE = [
    r"sebi (order|bars?|bans?|ban|restrains?|impounds?)", r"\bfraud\b", r"\bed raids?\b", r"enforcement directorate",
    r"auditor (resign|quits|resignation)", r"\bdefault(s|ed)?\b", r"insolvency", r"\bnclt\b", r"\bgsm\b", r"forensic audit",
    r"accounting (irregularit|lapse)", r"\bcbi\b", r"money laundering",
]
MODERATE = [
    r"\bpenalty\b", r"\bfine[ds]?\b", r"show[- ]cause", r"\bprobe\b", r"investigation", r"pledg", r"downgrade",
    r"(cfo|ceo|md|director) (resign|quits|steps down)", r"\basm\b", r"tax demand", r"\bnotice\b", r"recall", r"lawsuit",
    r"insider trading", r"rating watch", r"\bbreach\b", r"data leak",
]
_sev = [re.compile(p, re.I) for p in SEVERE]
_mod = [re.compile(p, re.I) for p in MODERATE]

SECTOR_WORDS = {
    "IT": ["IT services", "software", "tech spending", "H-1B", "outsourcing", "AI"],
    "Banking": ["RBI", "repo rate", "NPA", "credit growth", "bank"],
    "Energy": ["crude", "oil", "OPEC", "refining", "gas", "Hormuz"],
    "FMCG": ["consumption", "rural demand", "inflation", "monsoon"],
    "Auto": ["auto sales", "EV", "semiconductor"],
    "Pharma": ["USFDA", "drug", "pharma"],
}

ALLOCATION = {
    "conservative": {"Debt funds / FD": 45, "Nifty 50 index fund": 20, "Gold (SGB/ETF)": 20, "Liquid fund (emergency)": 15},
    "moderate": {"Nifty 50 index fund": 35, "Flexi/Mid-cap fund": 15, "Debt funds / FD": 25, "Gold (SGB/ETF)": 15, "Liquid fund (emergency)": 10},
    "aggressive": {"Nifty 50 index fund": 30, "Mid & small-cap funds": 30, "Debt funds / FD": 15, "Gold (SGB/ETF)": 10, "International / thematic": 10, "Liquid fund (emergency)": 5},
}


def _terms(h: dict) -> list[str]:
    base = h["ticker"].split(".")[0]
    terms = [base] + (h.get("aliases") or [])
    if h.get("name"):
        terms.append(h["name"])
        first = h["name"].split()[0]
        if len(first) > 3 and first.lower() not in {"tata", "state", "bank", "india", "indian"}:
            terms.append(first)
    return list(dict.fromkeys(t for t in terms if t))


def _match(stories: list[dict], terms: list[str]) -> list[dict]:
    out = []
    for s in stories:
        txt = f"{s['title']} {s['tldr']} {' '.join(s.get('entities', {}).get('companies', []))}"
        if any(textsim.contains_term(txt, t) for t in terms):
            out.append(s)
    return out


def compliance_scan(texts: list[tuple[str, str]]) -> tuple[float, bool, list[dict]]:
    """texts: list of (text, url). Returns (risk 0..1, hard_flag, flags)."""
    risk, hard, flags = 0.0, False, []
    for txt, url in texts:
        for p in _sev:
            m = p.search(txt)
            if m:
                hard = True
                risk = min(1.0, risk + 0.6)
                flags.append({"severity": "high", "signal": m.group(0), "text": txt[:160], "url": url})
                break
        else:
            for p in _mod:
                m = p.search(txt)
                if m:
                    risk = min(1.0, risk + 0.25)
                    flags.append({"severity": "medium", "signal": m.group(0), "text": txt[:160], "url": url})
                    break
    return round(risk, 2), hard, flags[:6]


def forecast_impact(forecasts: list[dict], h: dict) -> tuple[float, list[str]]:
    terms = _terms(h) + SECTOR_WORDS.get(h.get("sector") or "", [])
    score, notes = 0.0, []
    for f in forecasts:
        for sc in f.get("scenarios", []):
            lk = float(sc.get("likelihood", 0) or 0)
            for imp in sc.get("impacts", []):
                if imp.get("area") != "markets":
                    continue
                d = imp.get("detail", "")
                if any(textsim.contains_term(d, t) for t in terms):
                    sign = 1 if imp.get("direction") == "up" else -1
                    score += sign * lk * 0.6
                    notes.append(f"{f.get('thread_title')}: {d} ({imp.get('direction')}, p={lk})")
    return max(-1.0, min(1.0, round(score, 2))), notes[:3]


def decide(news: float, tech: float, comp: float, fc: float, hard: bool) -> tuple[str, float]:
    score = 0.35 * news + 0.25 * tech - 0.25 * comp + 0.15 * fc
    if hard:
        return "REVIEW", score
    if score > 0.4:
        return "ADD", score
    if score > 0.15:
        return "HOLD+", score
    if score >= -0.15:
        return "HOLD", score
    if score >= -0.4:
        return "TRIM", score
    return "EXIT", score


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    p, holdings = state["profile"], state["holdings"]
    stories = state.get("stories", [])
    forecasts = state.get("forecasts", [])
    await ctx.start(f"Monitoring {len(holdings)} holdings + scanning IPO, gold, silver, index opportunities")

    tickers = [h["ticker"] for h in holdings] + list(market.MACRO)
    hist = await market.history(tickers)
    await ctx.url("https://finance.yahoo.com", f"Price history for {len(hist)}/{len(tickers)} instruments", "api")

    symbols = [h["ticker"].split(".")[0] for h in holdings if h["ticker"].endswith(".NS")]
    ann = await market.nse_announcements(symbols)
    if ann:
        await ctx.url("https://www.nseindia.com/companies-listing/corporate-filings-announcements", f"NSE filings for {len(ann)} companies", "api")
    else:
        await ctx.think("NSE filings endpoint unavailable — relying on news for compliance signals")

    # Dedicated per-company news search (fresh, beyond today's feeds)
    async def company_news(h):
        q = f'"{h.get("name") or h["ticker"].split(".")[0]}"'
        items = await web.google_news(q + " SEBI OR results OR stock OR shares", limit=10, days=7)
        return h["ticker"], items

    extra = dict(await asyncio.gather(*(company_news(h) for h in holdings)))

    rows = []
    total_val = total_cost = 0.0
    for h in holdings:
        if h["avg_price"] <= 0 and h["ticker"] in hist and len(hist[h["ticker"]]) > 130:
            h["avg_price"] = round(float(hist[h["ticker"]].iloc[-127]), 2)
            await asyncio.to_thread(db.execute, "UPDATE holdings SET avg_price=? WHERE id=?", (h["avg_price"], h["id"]))
        ind = market.indicators(hist[h["ticker"]]) if h["ticker"] in hist else {}
        tscore, twhy = market.technical_score(ind)
        matched = _match(stories, _terms(h))
        search_items = extra.get(h["ticker"], [])
        if matched:
            wsum = sum(s["credibility"] for s in matched) or 1
            news = sum(s["sentiment"] * s["credibility"] for s in matched) / wsum
        else:
            from .distiller import lexicon_sentiment

            sents = [lexicon_sentiment(i["title"]) for i in search_items]
            news = sum(sents) / len(sents) if sents else 0.0
        texts = [(f"{s['title']}. {s['tldr']}", s["url"]) for s in matched]
        texts += [(i["title"], i["url"]) for i in search_items]
        texts += [(f"{a['subject']}. {a['text']}", a["url"]) for a in ann.get(h["ticker"].split(".")[0], [])]
        comp, hard, flags = compliance_scan(texts)
        fc, fc_notes = forecast_impact(forecasts, h)
        action, score = decide(news, tscore, comp, fc, hard)
        evidence_n = len(matched) + len(search_items) + (1 if ind else 0)
        conf = round(min(0.92, 0.45 + abs(score) * 0.6 + min(0.2, evidence_n * 0.02)), 2)
        value = (ind.get("price") or 0) * h["qty"]
        cost = h["avg_price"] * h["qty"]
        total_val += value
        total_cost += cost
        evidence = [{"title": s["title"], "url": s["url"], "credibility": s["credibility"]} for s in matched[:4]]
        evidence += [{"title": f"[{i['publisher']}] {i['title']}", "url": i["url"]} for i in search_items[:4]]
        rows.append(
            {
                "ticker": h["ticker"], "name": h.get("name") or h["ticker"], "sector": h.get("sector"), "qty": h["qty"],
                "avg_price": h["avg_price"], "price": ind.get("price"), "change_pct": ind.get("change_pct"),
                "value": round(value, 2), "pnl": round(value - cost, 2), "pnl_pct": round((value / cost - 1) * 100, 2) if cost and value else None,
                "indicators": ind, "scores": {"news": round(news, 2), "technical": tscore, "compliance": comp, "forecast": fc, "total": round(score, 3)},
                "action": action, "confidence": conf, "technical_reasons": twhy, "compliance_flags": flags, "hard_flag": hard,
                "forecast_notes": fc_notes, "evidence": evidence, "news_count": len(matched) + len(search_items),
                "reasons": [], "risks": [], "what_would_change_my_mind": "",
            }
        )
        await ctx.log(f"{h['ticker']}: {action} (score {score:+.2f}; news {news:+.2f}, tech {tscore:+.2f}, compliance {comp:.2f})")

    # ---------- market snapshot
    macro = {}
    for t, name in market.MACRO.items():
        if t in hist:
            ind = market.indicators(hist[t])
            ts, _ = market.technical_score(ind)
            macro[t] = {"name": name, **{k: ind.get(k) for k in ("price", "change_pct", "ret_1m", "ret_3m", "rsi14", "spark")}, "trend": "up" if ts > 0.15 else ("down" if ts < -0.15 else "sideways")}

    # ---------- IPOs
    ipo_list = await market.nse_ipos()
    ipo_news = [s for s in stories if re.search(r"\bIPO\b", s["title"])][:10]
    ipos = []
    if ipo_list or ipo_news:
        await ctx.log(f"Evaluating IPOs: {len(ipo_list)} from NSE, {len(ipo_news)} from news")

    # ---------- idle cash plan
    risk = (p.get("risk_profile") or "moderate").lower()
    alloc = dict(ALLOCATION.get(risk, ALLOCATION["moderate"]))
    cash = float(p.get("idle_cash") or 0)
    notes = []
    nifty = macro.get("^NSEI", {})
    gold = macro.get("GC=F", {})
    staggered = bool(nifty and (nifty.get("rsi14") or 50) > 68)
    if staggered:
        notes.append(f"Nifty RSI {nifty.get('rsi14')} is stretched — deploy equity via STP over 3–6 months instead of lump sum")
    geo_risk = any(
        any(i.get("area") == "markets" and textsim.contains_term(i.get("detail", ""), "gold") and i.get("direction") == "up" for sc in f.get("scenarios", []) for i in sc.get("impacts", []))
        for f in forecasts
    )
    if geo_risk or gold.get("trend") == "up":
        shift = 5
        debt_key = next((k for k in alloc if k.startswith("Debt")), None)
        gold_key = next((k for k in alloc if k.startswith("Gold")), None)
        if debt_key and gold_key and alloc[debt_key] > shift:
            alloc[debt_key] -= shift
            alloc[gold_key] += shift
            notes.append("Tilted +5% to gold: " + ("geopolitical forecasts point to safe-haven demand" if geo_risk else "gold in an uptrend"))
    plan = [{"bucket": k, "pct": v, "amount": round(cash * v / 100)} for k, v in alloc.items()]

    # ---------- LLM explanation layer (cannot change the action)
    if llm.available:
        compact = [
            {k: r[k] for k in ("ticker", "name", "action", "scores", "technical_reasons", "forecast_notes")}
            | {"flags": [f["signal"] for f in r["compliance_flags"]], "headlines": [e["title"][:120] for e in r["evidence"][:5]]}
            for r in rows
        ]
        ipo_txt = "\n".join(f"- {i}" for i in ipo_list[:8]) + "\n" + "\n".join(f"- NEWS: {s['title']} — {s['tldr'][:180]}" for s in ipo_news)
        data = await llm.json(
            f"""You are the Wealth agent of Apex Mind explaining decisions to an Indian retail investor
(risk profile: {risk}, idle cash ₹{cash:,.0f}). The ACTION for each holding was already decided by a rule engine —
do NOT change it; explain it using only the evidence given.

HOLDINGS: {db.dumps(compact)}

IPO INFORMATION:
{ipo_txt or '(none)'}

MARKET: {db.dumps({v['name']: {k: v.get(k) for k in ('price', 'ret_1m', 'trend')} for v in macro.values()})}

Return JSON:
{{"holdings":[{{"ticker":"...","reasons":["2-3 short evidence-based reasons"],"risks":["1-2"],"what_would_change_my_mind":"one line"}}],
  "ipos":[{{"name":"...","verdict":"APPLY|AVOID|WAIT","reasons":["..."],"evidence":"headline used"}}],
  "market_view":"2 sentences on gold, silver, equities today",
  "cash_note":"one sentence on how to deploy the idle cash given today's conditions"}}
Only include IPOs that actually appear in the IPO information.""",
            "Be concrete, cautious and evidence-based. Indian market context.",
            max_tokens=2500,
        )
        if isinstance(data, dict):
            by_t = {r["ticker"]: r for r in rows}
            for it in data.get("holdings", []) or []:
                r = by_t.get(it.get("ticker"))
                if r:
                    r["reasons"] = [str(x) for x in it.get("reasons", [])][:3]
                    r["risks"] = [str(x) for x in it.get("risks", [])][:2]
                    r["what_would_change_my_mind"] = str(it.get("what_would_change_my_mind", ""))
            ipos = [i for i in data.get("ipos", []) or [] if i.get("name")]
            if data.get("market_view"):
                notes.insert(0, data["market_view"])
            if data.get("cash_note"):
                notes.append(data["cash_note"])
    for r in rows:
        if not r["reasons"]:
            r["reasons"] = (r["technical_reasons"][:2] + [f"{r['news_count']} related news items, sentiment {r['scores']['news']:+.2f}"])
            if r["compliance_flags"]:
                r["reasons"].append(f"Compliance signal: {r['compliance_flags'][0]['signal']}")
    if not ipos:
        for i in ipo_list[:5]:
            ipos.append({"name": i["name"], "verdict": "WAIT", "reasons": ["Check subscription & valuation on the final day before applying"], "evidence": "NSE IPO list"})

    # ---------- cards
    cards = []
    for r in rows:
        if r["action"] in ("HOLD",) and not r["compliance_flags"]:
            continue
        cards.append(
            {
                "id": db.new_id("c_"), "type": "portfolio", "agent": NAME, "action": r["action"],
                "title": f"{r['action']}: {r['name']}",
                "summary": f"₹{r['price'] or '—'} ({(r['change_pct'] or 0):+.2f}%) · signal {r['scores']['total']:+.2f}",
                "confidence": r["confidence"], "priority": {"REVIEW": 5, "EXIT": 5, "TRIM": 4, "ADD": 4, "HOLD+": 2, "HOLD": 2}[r["action"]],
                "reasons": r["reasons"] + [f"⚠ {f['signal']}: {f['text'][:90]}" for f in r["compliance_flags"][:2]],
                "evidence": r["evidence"][:4] or [{"title": "Yahoo Finance price history", "url": f"https://finance.yahoo.com/quote/{r['ticker']}"}],
                "data": {"ticker": r["ticker"], "disclaimer": DISCLAIMER},
            }
        )
    for i in ipos[:3]:
        cards.append(
            {
                "id": db.new_id("c_"), "type": "opportunity", "agent": NAME, "action": i.get("verdict", "WAIT"),
                "title": f"IPO {i.get('verdict', 'WAIT')}: {i['name']}", "summary": "; ".join(i.get("reasons", [])[:1]),
                "confidence": 0.6, "priority": 3, "reasons": i.get("reasons", []),
                "evidence": [{"title": i.get("evidence") or "IPO news", "url": next((s["url"] for s in ipo_news if i["name"].split()[0].lower() in s["title"].lower()), "https://www.nseindia.com/market-data/all-upcoming-issues-ipo")}],
                "data": {"disclaimer": DISCLAIMER},
            }
        )
    if cash > 0:
        cards.append(
            {
                "id": db.new_id("c_"), "type": "opportunity", "agent": NAME, "action": "PLAN",
                "title": f"Deploy idle ₹{cash:,.0f} ({risk} profile)",
                "summary": " · ".join(f"{x['bucket']} {x['pct']}%" for x in plan[:4]),
                "confidence": 0.65, "priority": 3, "reasons": notes[:3] or ["Diversified by risk profile"],
                "evidence": [{"title": f"{v['name']}: {v.get('ret_1m')}% 1M, trend {v['trend']}", "url": f"https://finance.yahoo.com/quote/{t}"} for t, v in list(macro.items())[:3]],
                "data": {"plan": plan, "staggered": staggered, "disclaimer": DISCLAIMER},
            }
        )

    result = {
        "holdings": rows,
        "totals": {"value": round(total_val, 2), "cost": round(total_cost, 2), "pnl": round(total_val - total_cost, 2), "pnl_pct": round((total_val / total_cost - 1) * 100, 2) if total_cost and total_val else None},
        "macro": macro,
        "ipos": ipos,
        "ipo_list": ipo_list,
        "cash_plan": {"amount": cash, "risk": risk, "plan": plan, "notes": notes, "staggered": staggered},
        "disclaimer": DISCLAIMER,
    }
    acts = {}
    for r in rows:
        acts[r["action"]] = acts.get(r["action"], 0) + 1
    await ctx.metric(decisions=len(rows))
    await ctx.done("Portfolio decisions: " + ", ".join(f"{v}× {k}" for k, v in acts.items()), actions=acts)
    return {"wealth": result, "cards": cards}
