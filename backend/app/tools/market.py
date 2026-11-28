"""Market data via yfinance (free) + NSE public endpoints (best effort)."""
from __future__ import annotations

import asyncio
import math

import httpx
import pandas as pd

from ..config import settings

MACRO = {
    "^NSEI": "Nifty 50",
    "^BSESN": "Sensex",
    "GC=F": "Gold (USD/oz)",
    "SI=F": "Silver (USD/oz)",
    "CL=F": "Crude oil (WTI)",
    "INR=X": "USD/INR",
}


def _rsi(close: pd.Series, n: int = 14) -> float:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, 1e-9)
    return float((100 - 100 / (1 + rs)).iloc[-1])


def indicators(close: pd.Series) -> dict:
    close = close.dropna()
    if len(close) < 20:
        return {}
    last = float(close.iloc[-1])
    sma50 = float(close.tail(50).mean())
    sma200 = float(close.tail(200).mean()) if len(close) >= 120 else float("nan")
    hi52 = float(close.tail(252).max())

    def ret(days: int) -> float | None:
        if len(close) <= days:
            return None
        return round((last / float(close.iloc[-days - 1]) - 1) * 100, 2)

    out = {
        "price": round(last, 2),
        "prev_close": round(float(close.iloc[-2]), 2),
        "change_pct": round((last / float(close.iloc[-2]) - 1) * 100, 2),
        "sma50": round(sma50, 2),
        "sma200": None if math.isnan(sma200) else round(sma200, 2),
        "rsi14": round(_rsi(close), 1),
        "high_52w": round(hi52, 2),
        "drawdown_pct": round((last / hi52 - 1) * 100, 2),
        "ret_1w": ret(5),
        "ret_1m": ret(21),
        "ret_3m": ret(63),
        "spark": [round(float(x), 2) for x in close.tail(60).tolist()],
    }
    return out


def technical_score(ind: dict) -> tuple[float, list[str]]:
    """-1..1 with human-readable reasons."""
    if not ind:
        return 0.0, ["No price history available"]
    s, why = 0.0, []
    p, s50, s200, rsi = ind["price"], ind["sma50"], ind.get("sma200"), ind["rsi14"]
    if p > s50:
        s += 0.3; why.append(f"Price above 50-DMA ({s50})")
    else:
        s -= 0.3; why.append(f"Price below 50-DMA ({s50})")
    if s200:
        if s50 > s200:
            s += 0.25; why.append("50-DMA above 200-DMA (uptrend)")
        else:
            s -= 0.25; why.append("50-DMA below 200-DMA (downtrend)")
    if rsi > 72:
        s -= 0.2; why.append(f"RSI {rsi}: overbought")
    elif rsi < 30:
        s += 0.15; why.append(f"RSI {rsi}: oversold")
    if ind["drawdown_pct"] < -25:
        s -= 0.15; why.append(f"{ind['drawdown_pct']}% below 52-week high")
    m = ind.get("ret_1m")
    if m is not None:
        s += max(-0.2, min(0.2, m / 50))
    return max(-1.0, min(1.0, round(s, 3))), why


def _download(tickers: list[str]) -> dict[str, pd.Series]:
    import yfinance as yf

    out: dict[str, pd.Series] = {}
    if not tickers:
        return out
    try:
        df = yf.download(tickers, period="1y", interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    except Exception:
        df = None
    for t in tickers:
        try:
            if df is not None and not df.empty:
                ser = df[t]["Close"] if isinstance(df.columns, pd.MultiIndex) else df["Close"]
                ser = ser.dropna()
                if len(ser):
                    out[t] = ser
                    continue
            ser = yf.Ticker(t).history(period="1y", auto_adjust=True)["Close"].dropna()
            if len(ser):
                out[t] = ser
        except Exception:
            continue
    return out


async def history(tickers: list[str]) -> dict[str, pd.Series]:
    return await asyncio.to_thread(_download, tickers)


def _info(ticker: str) -> dict:
    import yfinance as yf

    try:
        i = yf.Ticker(ticker).info or {}
        return {"name": i.get("longName") or i.get("shortName"), "sector": i.get("sector"), "industry": i.get("industry")}
    except Exception:
        return {}


async def info(ticker: str) -> dict:
    return await asyncio.to_thread(_info, ticker)


async def quote(ticker: str) -> dict:
    h = await history([ticker])
    s = h.get(ticker)
    return indicators(s) if s is not None else {}


# ------------------------------------------------------------------ NSE (best effort; may be blocked)

async def _nse_client() -> httpx.AsyncClient:
    c = httpx.AsyncClient(
        timeout=12,
        headers={"User-Agent": settings.user_agent, "Accept": "application/json", "Referer": "https://www.nseindia.com/"},
        follow_redirects=True,
    )
    try:
        await c.get("https://www.nseindia.com/")
    except Exception:
        pass
    return c


async def nse_announcements(symbols: list[str], limit: int = 6) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    try:
        c = await _nse_client()
    except Exception:
        return out
    try:
        for sym in symbols:
            try:
                r = await c.get("https://www.nseindia.com/api/corporate-announcements", params={"index": "equities", "symbol": sym})
                if r.status_code != 200:
                    continue
                items = r.json()
                if isinstance(items, dict):
                    items = items.get("data", [])
                out[sym] = [
                    {
                        "subject": a.get("desc") or a.get("subject") or "",
                        "text": (a.get("attchmntText") or "")[:400],
                        "date": a.get("an_dt") or a.get("sort_date"),
                        "url": a.get("attchmntFile") or "",
                    }
                    for a in items[:limit]
                ]
            except Exception:
                continue
    finally:
        await c.aclose()
    return out


async def nse_ipos() -> list[dict]:
    try:
        c = await _nse_client()
    except Exception:
        return []
    res = []
    try:
        for ep in ("ipo-current-issue", "all-upcoming-issues?category=ipo"):
            try:
                r = await c.get(f"https://www.nseindia.com/api/{ep}")
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, dict):
                        data = data.get("data", [])
                    for d in data or []:
                        res.append(
                            {
                                "name": d.get("companyName") or d.get("symbol"),
                                "symbol": d.get("symbol"),
                                "price_band": d.get("issuePrice") or d.get("priceBand"),
                                "open": d.get("issueStartDate"),
                                "close": d.get("issueEndDate"),
                                "subscription": d.get("noOfTime"),
                                "status": d.get("status") or ep.split("?")[0],
                                "series": d.get("series"),
                            }
                        )
            except Exception:
                continue
    finally:
        await c.aclose()
    return res
