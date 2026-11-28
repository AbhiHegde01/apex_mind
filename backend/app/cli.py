"""CLI: `python -m app.cli run [--email]` runs the full pipeline once (for Task Scheduler / cron)."""
from __future__ import annotations

import argparse
import asyncio
import json

from . import db


async def _run(email: bool) -> None:
    from .graph import runs

    db.init_db()
    db.seed_demo_if_empty()
    run_id = await runs.start(send_email=email, trigger="cli")
    print("run", run_id)
    await runs.wait()
    r = db.one("SELECT status, stats FROM runs WHERE id=?", (run_id,))
    print(r["status"], json.dumps(db.loads(r["stats"], {}), indent=2))
    b = db.latest_output("brief") or {}
    print("\nTODAY IN 30 SECONDS:\n", b.get("headline"))
    for c in b.get("cards", []):
        print(f" [{c['action']:>7}] {c['title']}  ({int(c['confidence'] * 100)}%)")


def main() -> None:
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--email", action="store_true")
    args = ap.parse_args()
    if args.cmd == "run":
        asyncio.run(_run(args.email))


if __name__ == "__main__":
    main()
