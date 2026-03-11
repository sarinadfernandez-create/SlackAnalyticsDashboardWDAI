"""
jobs.py — APScheduler job definitions.

Three schedules:
  • stats_update   → every 6 hours  (re-fetch + analytics, no AI)
  • topic_refresh  → 1st of month   (re-fetch + re-run Claude)
  • wrapped_refresh→ Jan 1          (full year pull + Wrapped)

Run:  python -m scheduler.jobs
"""
import logging
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from scheduler.pipeline import run_stats_update, run_topic_refresh, run_wrapped_refresh

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("apscheduler")

scheduler = BlockingScheduler(timezone="America/New_York")  # ← change to your timezone


def start():
    # ── Every 6 hours ─────────────────────────────────────────────────────────
    scheduler.add_job(
        run_stats_update,
        CronTrigger(hour="0,6,12,18", minute=0),
        id="stats_update",
        name="Stats Update (every 6h)",
        replace_existing=True,
    )

    # ── 1st of every month at 2am ──────────────────────────────────────────────
    scheduler.add_job(
        run_topic_refresh,
        CronTrigger(day=1, hour=2, minute=0),
        id="topic_refresh",
        name="Topic Refresh (monthly)",
        replace_existing=True,
    )

    # ── Jan 1st at 3am ────────────────────────────────────────────────────────
    scheduler.add_job(
        run_wrapped_refresh,
        CronTrigger(month=1, day=1, hour=3, minute=0),
        id="wrapped_refresh",
        name="Wrapped Refresh (annual)",
        replace_existing=True,
    )

    print("📅 Scheduler started. Jobs registered:")
    for job in scheduler.get_jobs():
        print(f"   • {job.name} — next run: {job.next_run_time}")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n⛔ Scheduler stopped.")


if __name__ == "__main__":
    # Run once immediately on start (so you don't wait 6h for first data)
    print("🚀 Running initial stats update before starting scheduler...")
    run_stats_update()
    start()
