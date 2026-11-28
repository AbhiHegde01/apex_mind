"""Route, weather, air quality and traffic — all free (OSRM, Open-Meteo, TomTom free tier)."""
from __future__ import annotations

from ..config import settings
from .web import get_json

WMO = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    66: "freezing rain", 67: "freezing rain", 71: "snow", 80: "rain showers", 81: "heavy showers",
    82: "violent showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm",
}


async def route(home: dict, office: dict) -> dict:
    """Driving route via the public OSRM server. Falls back to a straight line."""
    try:
        url = (
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{home['lon']},{home['lat']};{office['lon']},{office['lat']}"
        )
        data = await get_json(url, params={"overview": "simplified", "geometries": "geojson"}, timeout=12)
        r = data["routes"][0]
        coords = [(c[1], c[0]) for c in r["geometry"]["coordinates"]]
        return {"distance_km": round(r["distance"] / 1000, 1), "duration_min": round(r["duration"] / 60), "coords": coords, "source": "OSRM"}
    except Exception:
        coords = [(home["lat"], home["lon"]), (office["lat"], office["lon"])]
        return {"distance_km": None, "duration_min": None, "coords": coords, "source": "straight-line"}


def sample_points(coords: list[tuple], n: int = 5) -> list[tuple]:
    if len(coords) <= n:
        return coords
    step = (len(coords) - 1) / (n - 1)
    return [coords[round(i * step)] for i in range(n)]


async def weather(points: list[tuple]) -> list[dict]:
    lats = ",".join(f"{p[0]:.4f}" for p in points)
    lons = ",".join(f"{p[1]:.4f}" for p in points)
    data = await get_json(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lats,
            "longitude": lons,
            "hourly": "precipitation_probability,precipitation,weather_code,wind_speed_10m,temperature_2m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code",
            "timezone": "Asia/Kolkata",
            "forecast_days": 2,
        },
    )
    return data if isinstance(data, list) else [data]


async def air_quality(lat: float, lon: float) -> dict | None:
    try:
        data = await get_json(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={"latitude": lat, "longitude": lon, "hourly": "us_aqi,pm2_5", "timezone": "Asia/Kolkata", "forecast_days": 1},
        )
        return data.get("hourly")
    except Exception:
        return None


async def traffic_incidents(coords: list[tuple]) -> list[dict] | None:
    """TomTom incidents in the route's bounding box. None = not configured / failed."""
    if not settings.tomtom_key:
        return None
    lats = [c[0] for c in coords]
    lons = [c[1] for c in coords]
    pad = 0.01
    bbox = f"{min(lons)-pad},{min(lats)-pad},{max(lons)+pad},{max(lats)+pad}"
    fields = "{incidents{type,geometry{type,coordinates},properties{iconCategory,magnitudeOfDelay,events{description},from,to,delay,roadNumbers}}}"
    try:
        data = await get_json(
            "https://api.tomtom.com/traffic/services/5/incidentDetails",
            params={"key": settings.tomtom_key, "bbox": bbox, "fields": fields, "language": "en-GB", "timeValidityFilter": "present"},
        )
    except Exception:
        return None
    out = []
    for inc in data.get("incidents", []):
        p = inc.get("properties", {})
        desc = "; ".join(e.get("description", "") for e in p.get("events", []) or [])
        out.append(
            {
                "category": p.get("iconCategory"),
                "magnitude": p.get("magnitudeOfDelay", 0),
                "description": desc,
                "from": p.get("from"),
                "to": p.get("to"),
                "delay_s": p.get("delay") or 0,
            }
        )
    return out


async def tomtom_travel_time(home: dict, office: dict) -> dict | None:
    if not settings.tomtom_key:
        return None
    try:
        url = f"https://api.tomtom.com/routing/1/calculateRoute/{home['lat']},{home['lon']}:{office['lat']},{office['lon']}/json"
        data = await get_json(url, params={"key": settings.tomtom_key, "traffic": "true", "travelMode": "car"})
        s = data["routes"][0]["summary"]
        return {"live_min": round(s["travelTimeInSeconds"] / 60), "delay_min": round(s.get("trafficDelayInSeconds", 0) / 60)}
    except Exception:
        return None
