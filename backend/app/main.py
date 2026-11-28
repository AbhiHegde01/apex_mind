"""FastAPI app: REST + WebSocket (live agent events) + SSE chat. Serves the built frontend if present."""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, scheduler
from .agents.verifier import verify_claim
from .chat import chat_stream
from .config import settings
from .events import bus
from .graph import AGENTS, runs
from .tools import market
from .tools.mailer import send_email


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    db.seed_demo_if_empty()
    db.execute("UPDATE runs SET status='interrupted' WHERE status='running'")
    scheduler.start()
    yield


app = FastAPI(title="Apex Mind", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ status / profile

@app.get("/api/status")
def status():
    last = db.one("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1")
    if last:
        last["stats"] = db.loads(last["stats"], {})
    job = scheduler.scheduler.get_job(scheduler.JOB_ID) if scheduler.scheduler.running else None
    return {
        "keys": settings.status(),
        "running": runs.running(),
        "current_run": runs.current if runs.running() else None,
        "last_run": last,
        "next_scheduled": str(getattr(job, "next_run_time", "")) if job else None,
        "agents": AGENTS,
    }


@app.get("/api/profile")
def get_profile():
    return db.get_profile()


@app.put("/api/profile")
def put_profile(data: dict):
    p = db.save_profile(data)
    if scheduler.scheduler.running:
        scheduler.reschedule()
    return p


@app.get("/api/tech-profile")
def get_tech():
    return db.get_tech_profile()


@app.put("/api/tech-profile")
def put_tech(data: dict):
    return db.save_tech_profile(data)


class Holding(BaseModel):
    ticker: str
    qty: float
    avg_price: float
    name: str | None = None
    sector: str | None = None
    buy_date: str | None = None
    aliases: str | None = None


@app.get("/api/holdings")
def list_holdings():
    return db.get_holdings()


@app.post("/api/holdings")
async def add_holding(h: Holding):
    t = h.ticker.strip().upper()
    if "." not in t and not t.startswith("^") and "=" not in t:
        t += ".NS"
    name, sector = h.name, h.sector
    if not name or not sector:
        info = await market.info(t)
        name = name or info.get("name") or t.split(".")[0]
        sector = sector or info.get("sector") or ""
    hid = db.execute(
        "INSERT INTO holdings(ticker, name, sector, qty, avg_price, buy_date, aliases) VALUES (?,?,?,?,?,?,?)",
        (t, name, sector, h.qty, h.avg_price, h.buy_date, h.aliases or ""),
    )
    return {"id": hid, "ticker": t, "name": name, "sector": sector}


@app.delete("/api/holdings/{hid}")
def del_holding(hid: int):
    db.execute("DELETE FROM holdings WHERE id=?", (hid,))
    return {"ok": True}


# ------------------------------------------------------------------ runs

class RunReq(BaseModel):
    send_email: bool = False


@app.post("/api/run")
async def start_run(req: RunReq):
    run_id = await runs.start(send_email=req.send_email, trigger="manual")
    return {"run_id": run_id}


@app.get("/api/runs")
def list_runs():
    rows = db.query("SELECT * FROM runs ORDER BY started_at DESC LIMIT 30")
    for r in rows:
        r["stats"] = db.loads(r["stats"], {})
    return rows


@app.get("/api/runs/{run_id}/events")
def run_events(run_id: str, screenshots: bool = True):
    rows = db.query("SELECT ts, agent, type, message, data FROM run_log WHERE run_id=? ORDER BY id", (run_id,))
    out = []
    for r in rows:
        if r["type"] == "screenshot" and not screenshots:
            continue
        r["data"] = db.loads(r["data"])
        r["run_id"] = run_id
        out.append(r)
    return out


@app.websocket("/ws/run/{run_id}")
async def ws_run(ws: WebSocket, run_id: str):
    await ws.accept()
    q = bus.subscribe(run_id)
    try:
        backlog = await asyncio.to_thread(run_events, run_id)
        for ev in backlog:
            await ws.send_text(json.dumps(ev, default=str))
        if any(e["type"] == "run_end" for e in backlog):
            await ws.close()
            return
        while True:
            ev = await q.get()
            await ws.send_text(json.dumps(ev, default=str))
            if ev["type"] == "run_end":
                break
        await ws.close()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(run_id, q)


# ------------------------------------------------------------------ outputs

@app.get("/api/brief/latest")
def brief_latest():
    return db.latest_output("brief") or {}


@app.get("/api/commute/latest")
def commute_latest():
    return db.latest_output("commute") or {}


@app.get("/api/portfolio")
def portfolio():
    return db.latest_output("wealth") or {}


@app.get("/api/tech")
def tech():
    return db.latest_output("tech") or {}


@app.get("/api/stories")
def stories(category: str | None = None, days: int = 2, limit: int = 300):
    rows = db.query(
        "SELECT data FROM stories WHERE created_at > ? ORDER BY created_at DESC LIMIT ?", (time.time() - days * 86400, limit)
    )
    out = [db.loads(r["data"], {}) for r in rows]
    if category:
        out = [s for s in out if s.get("category") == category]
    seen, uniq = set(), []
    for s in out:
        if s.get("id") not in seen:
            seen.add(s.get("id"))
            uniq.append(s)
    return uniq


@app.get("/api/threads")
def threads():
    ts = db.query("SELECT * FROM event_threads ORDER BY updated_at DESC LIMIT 50")
    for t in ts:
        t["entities"] = db.loads(t["entities"], {})
        t["events"] = db.query("SELECT * FROM thread_events WHERE thread_id=? ORDER BY ts", (t["id"],))
        fs = db.query("SELECT created_at, data FROM forecasts WHERE thread_id=? ORDER BY created_at DESC LIMIT 5", (t["id"],))
        t["forecasts"] = [{"created_at": f["created_at"], **db.loads(f["data"], {})} for f in fs]
        t.pop("keywords", None)
    return ts


class Claim(BaseModel):
    claim: str


@app.post("/api/verify")
async def verify(c: Claim):
    if not c.claim.strip():
        raise HTTPException(400, "Empty claim")
    return await verify_claim(c.claim.strip())


class ChatReq(BaseModel):
    message: str
    history: list[dict] = []


@app.post("/api/chat")
async def chat(req: ChatReq):
    async def gen():
        async for ev in chat_stream(req.message, req.history):
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/email/test")
async def email_test():
    from .agents.advisor import _env

    b = db.latest_output("brief")
    if not b:
        raise HTTPException(400, "Run the agents once first")
    html = _env.get_template("brief.html").render(b=b, date=time.strftime("%A, %d %B %Y"))
    ok, msg = await send_email(db.get_profile().get("email", ""), "Apex Mind · test brief", html, b.get("headline", ""))
    return {"sent": ok, "message": msg}


@app.get("/api/email/preview")
def email_preview():
    from fastapi.responses import HTMLResponse

    from .agents.advisor import _env

    b = db.latest_output("brief")
    if not b:
        return HTMLResponse("<p>No brief yet — run the agents first.</p>")
    return HTMLResponse(_env.get_template("brief.html").render(b=b, date=time.strftime("%A, %d %B %Y")))


# ------------------------------------------------------------------ frontend (production build)

DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
