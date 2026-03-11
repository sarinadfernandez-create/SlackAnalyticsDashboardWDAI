
import threading
from api.app import app
from scheduler import jobs
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from scheduler.pipeline import run_stats_update, run_topic_refresh, run_wrapped_refresh

if __name__ == "__main__":
    # Background scheduler (non-blocking so Flask can run in main thread)
    scheduler = BackgroundScheduler(timezone="America/New_York")

    scheduler.add_job(run_stats_update, CronTrigger(hour="0,6,12,18", minute=0), id="stats")
    scheduler.add_job(run_topic_refresh, CronTrigger(day=1, hour=2, minute=0), id="topics")
    scheduler.add_job(run_wrapped_refresh, CronTrigger(month=1, day=1, hour=3, minute=0), id="wrapped")

    print("Running initial stats update...")
    run_stats_update()

    scheduler.start()
    print("Scheduler running in background.")
    print("Jobs: stats (6h), topics (monthly), wrapped (annual)")

    print("Starting API server on http://localhost:5000")
    app.run(port=5000, debug=False, use_reloader=False)
