"""Offline unit tests for the decision logic (no network, no LLM)."""
import datetime as dt

import pandas as pd

from app.agents import advisor, verifier, wealth
from app.agents.commute import _merge, _window
from app.tools import factcheck, market, tech


# ---------------------------------------------------------------- Wealth decisions

def test_hard_compliance_flag_forces_review():
    risk, hard, flags = wealth.compliance_scan([("SEBI bars promoters of XYZ Ltd from markets over fund diversion", "u")])
    assert hard and risk >= 0.6 and flags[0]["severity"] == "high"
    action, _ = wealth.decide(news=0.9, tech=0.9, comp=risk, fc=0.5, hard=hard)
    assert action == "REVIEW"


def test_moderate_flag_is_not_hard():
    risk, hard, _ = wealth.compliance_scan([("Company receives show-cause notice on GST", "u")])
    assert not hard and 0 < risk < 0.6


def test_decision_thresholds():
    assert wealth.decide(1, 1, 0, 1, False)[0] == "ADD"
    assert wealth.decide(0, 0, 0, 0, False)[0] == "HOLD"
    assert wealth.decide(-1, -1, 1, -1, False)[0] == "EXIT"
    assert wealth.decide(-0.5, -0.3, 0.2, 0, False)[0] == "TRIM"


def test_technical_score_uptrend_positive():
    s = pd.Series([100 + i * 0.5 for i in range(260)])
    ind = market.indicators(s)
    score, why = market.technical_score(ind)
    assert ind["price"] > ind["sma50"] > ind["sma200"]
    assert score > 0 and why


def test_forecast_impact_maps_to_holding():
    f = [{"thread_title": "Hormuz", "scenarios": [{"likelihood": 0.6, "impacts": [{"area": "markets", "detail": "Crude oil spikes, refiners like Reliance gain", "direction": "up"}]}]}]
    score, notes = wealth.forecast_impact(f, {"ticker": "RELIANCE.NS", "name": "Reliance Industries", "aliases": [], "sector": "Energy"})
    assert score > 0 and notes


# ---------------------------------------------------------------- Verifier

def test_clickbait_detected():
    score, hits = factcheck.clickbait_score("SHOCKING!!! You won't believe this miracle cure")
    assert score >= 0.7 and hits


def test_credibility_ordering():
    corroborated = verifier.base_score(rep=88, source_count=5, clickbait=0)
    single = verifier.base_score(rep=88, source_count=1, clickbait=0)
    junk = verifier.base_score(rep=40, source_count=1, clickbait=1)
    assert corroborated > single > junk
    assert verifier.label(corroborated) == "Verified"
    assert verifier.label(junk) == "Likely false"


# ---------------------------------------------------------------- Commute

def _hourly(day, rain_prob, mm, code=63):
    times = [f"{day.isoformat()}T{h:02d}:00" for h in range(24)]
    return {
        "time": times,
        "precipitation_probability": [rain_prob] * 24,
        "precipitation": [mm] * 24,
        "weather_code": [code] * 24,
        "wind_speed_10m": [10] * 24,
        "temperature_2m": [24] * 24,
    }


def test_commute_window_detects_heavy_rain():
    day = dt.date.today()
    w = _merge([_window(_hourly(day, 90, 4.0), day, "09:00")])
    assert w["rain_prob"] == 90 and w["rain_mm"] >= 2


# ---------------------------------------------------------------- Tech Radar

def test_parse_dependencies():
    deps = tech.parse_dependencies("requests==2.19.0\nfastapi==0.110.0  # api\naxios@0.21.1\n\"lodash\": \"^4.17.15\",")
    names = {(d["name"], d["ecosystem"]) for d in deps}
    assert ("requests", "PyPI") in names and ("axios", "npm") in names and ("lodash", "npm") in names


# ---------------------------------------------------------------- Advisor self-critique

def test_advisor_rejects_cards_without_evidence():
    cards = [
        {"title": "SWITCH: take the metro", "action": "SWITCH", "confidence": 0.8, "priority": 5, "evidence": [{"url": "x"}]},
        {"title": "ADD: something", "action": "ADD", "confidence": 0.7, "priority": 4, "evidence": []},
        {"title": "TRY: weak", "action": "TRY", "confidence": 0.2, "priority": 3, "evidence": [{"url": "y"}]},
    ]
    kept, rejected = advisor.critique(cards)
    assert [c["action"] for c in kept] == ["SWITCH"]
    assert len(rejected) == 2
