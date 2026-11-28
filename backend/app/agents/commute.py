"""Commute agent: personal context. Checks rain/thunderstorm/air quality along the user's real route at their
departure times, live traffic incidents (TomTom) and local civic news (closures, waterlogging, protests) on the
route's landmarks, then decides GO / CAUTION / SWITCH with an alternative."""
from __future__ import annotations

import datetime as dt

from .. import db, textsim
from ..events import AgentCtx
from ..tools import geo

NAME = "commute"
ALERT_WORDS = ["waterlogging", "waterlogged", "flood", "closure", "closed", "diversion", "diverted", "protest", "bandh",
               "accident", "jam", "traffic", "road work", "roadwork", "metro work", "tree fall", "pothole", "rally", "procession", "strike"]


def _window(hourly: dict, day: dt.date, hhmm: str, before: int = 1, after: int = 1) -> dict:
    h, m = (int(x) for x in hhmm.split(":"))
    target = dt.datetime.combine(day, dt.time(h, 0))
    times = hourly.get("time", [])
    idx = [i for i, t in enumerate(times) if abs((dt.datetime.fromisoformat(t) - target).total_seconds()) <= 3600 * max(before, after)]
    if not idx:
        return {}
    pp = [hourly["precipitation_probability"][i] or 0 for i in idx]
    mm = [hourly["precipitation"][i] or 0 for i in idx]
    wc = [hourly["weather_code"][i] or 0 for i in idx]
    wind = [hourly["wind_speed_10m"][i] or 0 for i in idx]
    temp = [hourly["temperature_2m"][i] for i in idx]
    return {"rain_prob": max(pp), "rain_mm": round(sum(mm), 1), "codes": sorted(set(wc)), "wind": max(wind), "temp": round(sum(temp) / len(temp), 1)}


def _merge(windows: list[dict]) -> dict:
    windows = [w for w in windows if w]
    if not windows:
        return {}
    return {
        "rain_prob": max(w["rain_prob"] for w in windows),
        "rain_mm": max(w["rain_mm"] for w in windows),
        "codes": sorted({c for w in windows for c in w["codes"]}),
        "wind": max(w["wind"] for w in windows),
        "temp": round(sum(w["temp"] for w in windows) / len(windows), 1),
    }


def _describe(codes: list[int]) -> str:
    worst = max(codes) if codes else 0
    return geo.WMO.get(worst, "—")


async def run(state: dict) -> dict:
    ctx = AgentCtx(state["run_id"], NAME)
    p = state["profile"]
    home, office = p["home"], p["office"]
    vehicle = (p.get("vehicle") or "bike").lower()
    await ctx.start(f"Checking your {vehicle} route {home['label']} → {office['label']}")

    now = dt.datetime.now()
    back_h = int(p.get("commute_back", "18:30").split(":")[0])
    day = now.date() if now.hour < back_h else now.date() + dt.timedelta(days=1)
    workday = day.weekday() in (p.get("work_days") or [0, 1, 2, 3, 4])

    r = await geo.route(home, office)
    await ctx.url("https://router.project-osrm.org", f"Route: {r['distance_km']} km, ~{r['duration_min']} min ({r['source']})", "api")
    pts = geo.sample_points(r["coords"], 5)

    try:
        wx = await geo.weather(pts)
        await ctx.url("https://open-meteo.com", f"Hourly forecast for {len(pts)} points along the route", "api")
    except Exception as e:
        wx = []
        await ctx.error(f"Weather unavailable: {e}")
    out_w = _merge([_window(w["hourly"], day, p.get("commute_out", "09:00")) for w in wx])
    back_w = _merge([_window(w["hourly"], day, p.get("commute_back", "18:30")) for w in wx])
    daily = {}
    if wx:
        d = wx[0]["daily"]
        i = d["time"].index(day.isoformat()) if day.isoformat() in d["time"] else 0
        daily = {
            "date": d["time"][i], "t_max": d["temperature_2m_max"][i], "t_min": d["temperature_2m_min"][i],
            "rain_prob": d["precipitation_probability_max"][i], "rain_mm": d["precipitation_sum"][i],
            "condition": geo.WMO.get(d["weather_code"][i], "—"),
        }

    aq = await geo.air_quality(home["lat"], home["lon"])
    aqi = None
    if aq and aq.get("us_aqi"):
        vals = [v for v in aq["us_aqi"] if v is not None]
        aqi = max(vals) if vals else None

    incidents = await geo.traffic_incidents(r["coords"])
    live = await geo.tomtom_travel_time(home, office)
    if incidents is not None:
        await ctx.url("https://api.tomtom.com", f"{len(incidents)} live traffic incidents in the route corridor", "api")
    else:
        await ctx.think("No TomTom key — using civic news for traffic signals")

    # Local news matching the route landmarks + alert words
    landmarks = p.get("route_landmarks", [])
    alerts = []
    for s in state.get("stories", []):
        txt = f"{s['title']} {s['tldr']} {s.get('summary', '')}"
        hit_l = [l for l in landmarks if textsim.contains_term(txt, l)]
        hit_w = [w for w in ALERT_WORDS if textsim.contains_term(txt, w)]
        city_hit = textsim.contains_term(txt, p.get("city", "Bengaluru")) or textsim.contains_term(txt, "Bangalore")
        if hit_w and (hit_l or (city_hit and s["category"] == "Bengaluru")) and s["credibility"] >= 40:
            alerts.append({"title": s["title"], "url": s["url"], "landmarks": hit_l, "words": hit_w[:3], "credibility": s["credibility"]})
    alerts = alerts[:6]
    if alerts:
        await ctx.log(f"{len(alerts)} civic/traffic reports mention your route", items=[a["title"] for a in alerts])

    # ---------- decision
    reasons, action, conf = [], "GO", 0.7
    two_wheeler = vehicle in {"bike", "scooter", "motorcycle", "cycle", "bicycle", "two-wheeler"}
    worst = _merge([out_w, back_w])
    thunder = any(c >= 95 for c in worst.get("codes", []))
    rp, mm = worst.get("rain_prob", 0), worst.get("rain_mm", 0)

    def bump(new: str, c: float):
        nonlocal action, conf
        order = {"GO": 0, "CAUTION": 1, "SWITCH": 2}
        if order[new] > order[action]:
            action, conf = new, c
        elif order[new] == order[action]:
            conf = max(conf, c)

    if out_w:
        reasons.append(f"Morning ({p.get('commute_out')}): {out_w['rain_prob']}% rain chance, {out_w['rain_mm']} mm, {_describe(out_w['codes'])}")
    if back_w:
        reasons.append(f"Evening ({p.get('commute_back')}): {back_w['rain_prob']}% rain chance, {back_w['rain_mm']} mm, {_describe(back_w['codes'])}")
    if thunder:
        bump("SWITCH", 0.85); reasons.append("Thunderstorm forecast during commute hours")
    if two_wheeler:
        if rp >= 60 or mm >= 2:
            bump("SWITCH", min(0.95, 0.55 + rp / 250 + mm / 20))
        elif rp >= 35:
            bump("CAUTION", 0.6 + rp / 300); reasons.append("Carry a raincoat; roads may be slippery")
        if worst.get("wind", 0) >= 35:
            bump("CAUTION", 0.65); reasons.append(f"Strong winds up to {worst['wind']} km/h")
        if aqi and aqi >= 150:
            bump("CAUTION", 0.6); reasons.append(f"Air quality poor (US AQI {aqi}) — wear an N95 mask on the bike")
    else:
        if mm >= 10:
            bump("CAUTION", 0.65); reasons.append("Heavy rain may cause waterlogging and slow traffic")
    severe_inc = [i for i in (incidents or []) if i["category"] in (8, 9) or (i["magnitude"] or 0) >= 3]
    if severe_inc:
        bump("SWITCH" if len(severe_inc) >= 2 else "CAUTION", 0.7)
        for i in severe_inc[:3]:
            reasons.append(f"Traffic: {i['description'] or 'incident'} ({i.get('from') or ''} → {i.get('to') or ''})")
    if live and live.get("delay_min", 0) >= 15:
        bump("CAUTION", 0.7); reasons.append(f"Live traffic delay of {live['delay_min']} min on the route")
    if alerts:
        strong = [a for a in alerts if a["landmarks"] and any(w in a["words"] for w in ("waterlogging", "waterlogged", "flood", "closure", "closed", "diversion", "protest", "bandh"))]
        bump("SWITCH" if strong else "CAUTION", 0.72 if strong else 0.6)
        for a in alerts[:2]:
            reasons.append(f"News: {a['title'][:110]}")
    if not workday:
        reasons.insert(0, "Not a work day — advisory for any trips along this route")

    alt = p.get("alt_modes") or "cab / bus / metro"
    titles = {
        "GO": f"GO: {vehicle.title()} is fine today",
        "CAUTION": f"CAUTION: {vehicle.title()} OK, but be prepared",
        "SWITCH": f"SWITCH: Avoid the {vehicle} today — take {alt.split(',')[0]}",
    }
    evidence = [{"title": "Open-Meteo hourly forecast", "url": f"https://open-meteo.com/en/docs#latitude={home['lat']}&longitude={home['lon']}"}]
    evidence += [{"title": a["title"], "url": a["url"]} for a in alerts[:3]]
    if incidents is not None:
        evidence.append({"title": "TomTom live traffic", "url": "https://www.tomtom.com/traffic-index/"})

    card = {
        "id": db.new_id("c_"),
        "type": "commute",
        "agent": NAME,
        "action": action,
        "title": titles[action],
        "summary": f"{home['label']} → {office['label']} · {r['distance_km'] or '?'} km · ~{(live or {}).get('live_min') or r['duration_min'] or '?'} min",
        "confidence": round(conf, 2),
        "priority": {"GO": 2, "CAUTION": 3, "SWITCH": 5}[action],
        "reasons": reasons,
        "evidence": evidence,
        "data": {"alternatives": alt, "workday": workday, "day": day.isoformat()},
    }
    result = {
        "action": action,
        "day": day.isoformat(),
        "route": {"distance_km": r["distance_km"], "duration_min": r["duration_min"], "coords": r["coords"][:: max(1, len(r["coords"]) // 80)]},
        "morning": out_w,
        "evening": back_w,
        "daily": daily,
        "aqi": aqi,
        "incidents": incidents or [],
        "live": live,
        "alerts": alerts,
        "card": card,
    }
    await ctx.done(f"Decision: {action} ({int(conf * 100)}% confidence)", action=action)
    return {"commute": result, "cards": [card]}
