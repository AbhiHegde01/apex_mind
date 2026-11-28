"""Exercises the LLM-powered code paths of Distiller → Verifier → Chronicle → Advisor with a fake LLM
(no network, no API key). Guards the JSON-parsing / merging logic that only runs when a key is configured."""
import asyncio
import re
import time

import pytest

from app import db
from app.config import settings
from app.llm import llm, parse_json


@pytest.fixture()
def tmpdb(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    db.init_db()
    db.seed_demo_if_empty()
    yield


@pytest.fixture()
def fake_llm(monkeypatch):
    async def fake_json(prompt, system="", max_tokens=0):
        if "For each story below" in prompt:
            ids = re.findall(r"ID: (\w+)", prompt)
            return {"items": [{"id": i, "category": "World", "tldr": "Fact-only summary.", "key_points": ["k1", "k2"],
                               "entities": {"companies": ["Reliance"], "places": ["Iran"], "people": []},
                               "sentiment": -0.4, "importance": 5, "why_it_matters": "Affects your oil-linked holdings."} for i in ids]}
        if "professional fact-checker" in prompt:
            return {"items": [{"index": 0, "adjust": -20, "red_flags": ["unverified"], "note": "Only one obscure source"}]}
        if "EXISTING EVENT THREADS" in prompt:
            ids = re.findall(r"^(\w{14}): ", prompt, flags=re.M)
            return {"assign": [{"story": i, "thread": "new", "title": "US–Iran tensions"} for i in ids]}
        if "EVENT THREAD:" in prompt:
            return {"summary": "Tensions rising.", "cause_effect": "Troops → Hormuz risk → crude ↑",
                    "scenarios": [{"scenario": "Strait of Hormuz disruption", "likelihood": 0.4, "horizon": "weeks", "triggers": ["naval clash"],
                                   "impacts": [{"area": "markets", "detail": "Crude up, Reliance refining margins up", "direction": "up"},
                                               {"area": "household", "detail": "LPG prices may rise", "direction": "up"}]}],
                    "user_actions": [{"action": "Book an LPG refill this week", "why": "Supply risk", "urgency": 4}],
                    "previous_review": []}
        return None

    async def fake_complete(prompt, system="", **kw):
        return "Book an LPG refill. Markets jittery on Iran."

    monkeypatch.setattr(type(llm), "available", property(lambda self: True))
    monkeypatch.setattr(llm, "json", fake_json)
    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm, "providers", lambda: ["fake"])


def _articles():
    now = time.time()
    base = [
        ("US sends more troops near Iran as tensions rise", "Pentagon deploys additional forces to the Gulf region amid Iran tensions.", "BBC", 90),
        ("US deploys additional troops near Iran amid rising tensions", "More American forces head to the Gulf as Iran tensions grow.", "The Hindu", 88),
        ("SHOCKING!!! Secret miracle oil discovered under Bengaluru", "You won't believe this viral claim.", "randomblog", 30),
    ]
    out = []
    for i, (t, s, o, rep) in enumerate(base):
        out.append({"id": f"a{i}", "title": t, "url": f"https://ex.com/{i}", "domain": "ex.com", "outlet": o, "feed": o,
                    "feed_category": "World", "summary": s, "text": s * 5, "published": now, "reputation": rep, "via_search": False})
    return out


def test_parse_json_variants():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! here: {"b": [1,2]} thanks') == {"b": [1, 2]}
    assert parse_json("nope") is None


def test_pipeline_with_fake_llm(tmpdb, fake_llm, monkeypatch):
    from app.agents import advisor, chronicle, distiller, verifier
    from app.tools import factcheck

    async def no_fc(q):
        return []

    monkeypatch.setattr(factcheck, "google_factcheck", no_fc)

    async def go():
        state = {"run_id": "test", "profile": db.get_profile(), "holdings": db.get_holdings(), "tech_profile": db.get_tech_profile(),
                 "raw_articles": _articles(), "cards": []}
        state.update(await distiller.run(state))
        stories = state["stories"]
        assert len(stories) == 2, "two troop stories must merge into one cluster"
        merged = next(s for s in stories if s["source_count"] == 2)
        assert merged["tldr"] == "Fact-only summary." and merged["importance"] == 5

        state.update(await verifier.run(state))
        junk = next(s for s in state["stories"] if "SHOCKING" in s["title"])
        assert junk["credibility"] < 40 and junk["cred_label"] == "Likely false"
        assert merged["credibility"] > junk["credibility"]

        out = await chronicle.run(state)
        state["stories"], state["forecasts"] = out["stories"], out["forecasts"]
        state["cards"] += out["cards"]
        assert db.one("SELECT COUNT(*) n FROM event_threads")["n"] == 1
        assert state["forecasts"] and state["forecasts"][0]["scenarios"][0]["likelihood"] == 0.4
        assert any(c["action"] == "PREPARE" for c in out["cards"])

        res = await advisor.run(state)
        b = res["brief"]
        assert b["headline"].startswith("Book an LPG")
        assert b["developing"] and b["flagged"]
        return b

    asyncio.run(go())


def test_wealth_forecast_link():
    from app.agents import wealth

    f = [{"thread_title": "US–Iran", "scenarios": [{"likelihood": 0.4, "impacts": [{"area": "markets", "detail": "Crude up, Reliance refining margins up", "direction": "up"}]}]}]
    s, notes = wealth.forecast_impact(f, {"ticker": "RELIANCE.NS", "name": "Reliance Industries", "aliases": ["RIL"], "sector": "Energy"})
    assert s > 0 and "US–Iran" in notes[0]
