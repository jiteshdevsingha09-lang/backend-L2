from apscheduler.schedulers.background import BackgroundScheduler
from .agents import scout_agent, apply_agent, work_agent, deliver_agent, payout_agent

scheduler = BackgroundScheduler(timezone="UTC")


def start_scheduler():
    scheduler.add_job(scout_agent.run, "interval", minutes=60, id="scout_agent", replace_existing=True)
    scheduler.add_job(apply_agent.run, "interval", minutes=30, id="apply_agent", replace_existing=True)
    scheduler.add_job(work_agent.run, "interval", minutes=30, id="work_agent", replace_existing=True)
    scheduler.add_job(deliver_agent.run, "interval", minutes=30, id="deliver_agent", replace_existing=True)
    scheduler.add_job(payout_agent.run, "interval", minutes=15, id="payout_agent", replace_existing=True)
    scheduler.start()
