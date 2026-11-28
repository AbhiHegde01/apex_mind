"""LangGraph supervisor wiring the 8 specialist agents.

    orchestrator → scout → distiller → verifier → chronicle ─┬→ commute ──┐
                                                            ├→ wealth ───┼→ advisor → END
                                                            └→ techradar ┘
The orchestrator plans which specialists to run (from the user's profile); they run in parallel.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import operator
import time
import traceback
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import db
from .agents import advisor, chronicle, commute, distiller, scout, techradar, verifier, wealth
from .events import AgentCtx, bus
from .llm import llm

AGENTS = ["orchestrator", "scout", "distiller", "verifier", "chronicle", "commute", "wealth", "techradar", "advisor"]
SPECIALISTS = ["commute", "wealth", "techradar"]


class State(TypedDict, total=False):
    run_id: str
    send_email: bool
    profile: dict
    holdings: list
    tech_profile: dict
    plan: list
    raw_articles: list
    stories: list
    forecasts: list
    commute: dict
    wealth: dict
    tech: dict
    cards: Annotated[list, operator.add]
    brief: dict


async def orchestrator(state: State) -> dict:
    ctx = AgentCtx(state["run_id"], "orchestrator")
    await ctx.start("Loading your context and planning today's run")
    profile = await asyncio.to_thread(db.get_profile)
    holdings = await asyncio.to_thread(db.get_holdings)
    tech = await asyncio.to_thread(db.get_tech_profile)
    plan = []
    today = dt.date.today()
    if profile.get("home") and profile.get("office"):
        wd = today.weekday() in (profile.get("work_days") or [0, 1, 2, 3, 4])
        plan.append({"agent": "commute", "why": f"{'Work day' if wd else 'Weekend'}: check the {profile.get('vehicle')} route for rain, traffic, closures"})
    if holdings or profile.get("idle_cash"):
        plan.append({"agent": "wealth", "why": f"{len(holdings)} holdings to monitor; ₹{profile.get('idle_cash', 0):,} idle cash to plan"})
    if tech.get("skills") or tech.get("dependencies"):
        plan.append({"agent": "techradar", "why": f"Match new tools to your stack ({', '.join(tech.get('skills', [])[:4])}) and scan dependencies"})
    await ctx.think("Mode: " + (f"LLM reasoning via {', '.join(llm.providers())}" if llm.available else "rule-based (no LLM key configured)"))
    await bus.emit(state["run_id"], "orchestrator", "plan", "Run plan", {"steps": ["scout", "distiller", "verifier", "chronicle"] + [p["agent"] for p in plan] + ["advisor"], "specialists": plan})
    for p in plan:
        await ctx.log(f"→ {p['agent']}: {p['why']}")
    await ctx.done(f"Plan ready: 4 core agents + {len(plan)} specialists in parallel")
    return {"profile": profile, "holdings": holdings, "tech_profile": tech, "plan": plan, "cards": []}


def _route(state: State) -> list[str]:
    chosen = [p["agent"] for p in state.get("plan", []) if p["agent"] in SPECIALISTS]
    return chosen or ["advisor"]


def _guard(name: str, fn):
    """Wrap an agent so one failure never kills the run (the agent reports the error and returns nothing)."""

    async def node(state: State) -> dict:
        try:
            return await fn(state)
        except Exception as e:
            traceback.print_exc()
            await bus.emit(state["run_id"], name, "error", f"{type(e).__name__}: {e}")
            return {}

    node.__name__ = name
    return node


def build_graph():
    g = StateGraph(State)
    g.add_node("orchestrator", orchestrator)
    g.add_node("scout", _guard("scout", scout.run))
    g.add_node("distiller", _guard("distiller", distiller.run))
    g.add_node("verifier", _guard("verifier", verifier.run))
    g.add_node("chronicle", _guard("chronicle", chronicle.run))
    g.add_node("commute", _guard("commute", commute.run))
    g.add_node("wealth", _guard("wealth", wealth.run))
    g.add_node("techradar", _guard("techradar", techradar.run))
    g.add_node("advisor", _guard("advisor", advisor.run))
    g.add_edge(START, "orchestrator")
    g.add_edge("orchestrator", "scout")
    g.add_edge("scout", "distiller")
    g.add_edge("distiller", "verifier")
    g.add_edge("verifier", "chronicle")
    g.add_conditional_edges("chronicle", _route, ["commute", "wealth", "techradar", "advisor"])
    for s in SPECIALISTS:
        g.add_edge(s, "advisor")
    g.add_edge("advisor", END)
    return g.compile()


GRAPH = build_graph()


# ------------------------------------------------------------------ run manager

class RunManager:
    def __init__(self) -> None:
        self.current: str | None = None
        self._task: asyncio.Task | None = None

    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self, send_email: bool = False, trigger: str = "manual") -> str:
        if self.running() and self.current:
            return self.current
        run_id = db.new_id("r_")
        await asyncio.to_thread(
            db.execute,
            "INSERT INTO runs(id, started_at, status, trigger, send_email) VALUES (?,?,?,?,?)",
            (run_id, time.time(), "running", trigger, int(send_email)),
        )
        self.current = run_id
        self._task = asyncio.create_task(self._run(run_id, send_email))
        return run_id

    async def wait(self) -> None:
        if self._task:
            await self._task

    async def _run(self, run_id: str, send_email: bool) -> None:
        t0 = time.time()
        llm.calls = llm.cache_hits = 0
        await bus.emit(run_id, "system", "run_start", "Run started", {"agents": AGENTS})
        status, final = "done", {}
        try:
            final = await GRAPH.ainvoke({"run_id": run_id, "send_email": send_email, "cards": []}, {"recursion_limit": 40})
        except Exception as e:
            traceback.print_exc()
            status = "error"
            await bus.emit(run_id, "system", "error", f"Run failed: {e}")
        for key in ("brief", "commute", "wealth", "tech"):
            if final.get(key):
                await asyncio.to_thread(db.save_output, run_id, key, final[key])
        if final.get("forecasts") is not None:
            await asyncio.to_thread(db.save_output, run_id, "forecasts", final.get("forecasts"))
        stats = (final.get("brief") or {}).get("stats", {})
        stats["duration_s"] = round(time.time() - t0, 1)
        await asyncio.to_thread(
            db.execute, "UPDATE runs SET finished_at=?, status=?, stats=? WHERE id=?", (time.time(), status, db.dumps(stats), run_id)
        )
        await bus.emit(run_id, "system", "run_end", f"Run {status} in {stats['duration_s']}s", stats)


runs = RunManager()
