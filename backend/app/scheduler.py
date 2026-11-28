"""Daily brief scheduler (runs inside the API process). For laptop-off reliability use `python -m app.cli run --email`
from Windows Task Scheduler or a GitHub Actions cron instead."""
from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from . import db
from .config import settings
from .graph import runs

scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
JOB_ID = "daily_brief"


async def _job() -> None:
    await runs.start(send_email=True, trigger="scheduled")


def reschedule() -> dict:
    p = db.get_profile()
    h, m = (int(x) for x in (p.get("brief_time") or "08:00").split(":"))
    total = h * 60 + m - settings.run_lead_minutes
    total %= 24 * 60
    trig = CronTrigger(hour=total // 60, minute=total % 60, timezone="Asia/Kolkata")
    if scheduler.get_job(JOB_ID):
        scheduler.reschedule_job(JOB_ID, trigger=trig)
    else:
        scheduler.add_job(_job, trig, id=JOB_ID, misfire_grace_time=1800, coalesce=True)
    job = scheduler.get_job(JOB_ID)
    nxt = getattr(job, "next_run_time", None) if job else None
    return {"brief_time": p.get("brief_time"), "next_run": str(nxt) if nxt else None}


def start() -> None:
    if not settings.scheduler_enabled:
        return
    reschedule()
    if not scheduler.running:
        scheduler.start()
