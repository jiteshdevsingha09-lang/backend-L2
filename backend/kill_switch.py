import os
from datetime import datetime, timedelta

from backend.database import SessionLocal, Wallet, log_action

WEEKLY_GOAL = 700


def get_sunday_midnight():
    now = datetime.utcnow()
    days_until_sunday = (6 - now.weekday()) % 7
    sunday = now + timedelta(days=days_until_sunday)
    deadline = sunday.replace(hour=23, minute=59, second=59, microsecond=0)
    if deadline <= now and now.weekday() != 6:
        deadline += timedelta(days=7)
    return deadline


def get_required_rate(earned, deadline):
    now = datetime.utcnow()
    hours_left = (deadline - now).total_seconds() / 3600
    if hours_left <= 0:
        return 999999
    remaining = max(0, WEEKLY_GOAL - earned)
    return remaining / hours_left


def _get_earned(db):
    wallet = db.query(Wallet).first()
    return float(wallet.balance_usd or 0) if wallet else 0


def check_kill_switch():
    db = SessionLocal()
    try:
        earned = _get_earned(db)
        deadline = get_sunday_midnight()
        now = datetime.utcnow()
        time_left = deadline - now
        hours_left = time_left.total_seconds() / 3600
        remaining = max(0, WEEKLY_GOAL - earned)
        pct = (earned / WEEKLY_GOAL) * 100

        if earned >= WEEKLY_GOAL:
            log_action(
                db,
                agent="kill_switch",
                platform="System",
                gig_title="Weekly Goal",
                action=f"GOAL REACHED! Earned ${earned:.2f}. Agent resting until next week.",
                status="done",
                amount=earned,
            )
            print(f"[KILL SWITCH] GOAL REACHED ${earned:.2f}")
            return {
                "status": "goal_reached",
                "earned": earned,
                "message": "Goal reached! Agent resting.",
            }

        if hours_left <= 0:
            log_action(
                db,
                agent="kill_switch",
                platform="System",
                gig_title="DEADLINE MISSED",
                action=f"DEADLINE MISSED. Earned ${earned:.2f} of ${WEEKLY_GOAL}. Agent continues running.",
                status="warning",
                amount=earned,
            )
            print(f"[KILL SWITCH] DEADLINE MISSED. Earned ${earned:.2f}. Continuing without shutdown...")
            return {
                "status": "deadline_missed",
                "earned": earned,
                "message": f"Deadline missed, but agent continues.",
            }

        total_hours = 7 * 24
        elapsed_hours = total_hours - hours_left
        time_pct_used = elapsed_hours / total_hours

        if time_pct_used > 0.5 and pct < 30:
            log_action(
                db,
                agent="kill_switch",
                platform="System",
                gig_title="WARNING",
                action=(
                    f"WARNING: Only ${earned:.2f} earned ({pct:.0f}%) "
                    f"with {hours_left:.0f}hrs left. Speeding up agents."
                ),
                status="running",
                amount=earned,
            )
            print(f"[KILL SWITCH] WARNING ${earned:.2f} / ${WEEKLY_GOAL} ({hours_left:.0f}hrs left)")
            return {
                "status": "warning",
                "earned": earned,
                "hours_left": hours_left,
                "required_rate": get_required_rate(earned, deadline),
                "message": f"WARNING: Need ${remaining:.2f} more in {hours_left:.0f}hrs",
            }

        print(f"[KILL SWITCH] ON TRACK ${earned:.2f} / ${WEEKLY_GOAL} ({hours_left:.0f}hrs left)")
        return {
            "status": "on_track",
            "earned": earned,
            "hours_left": hours_left,
            "required_rate": get_required_rate(earned, deadline),
            "message": "On track",
        }
    finally:
        db.close()


def kill_agent():
    db = SessionLocal()
    try:
        log_action(
            db,
            agent="kill_switch",
            platform="System",
            gig_title="AGENT KILLED",
            action="AgentX has been killed. Did not reach $700 goal. Restart next Monday.",
            status="failed",
        )
    finally:
        db.close()

    print("[KILL SWITCH] Agent killed")
    print("[KILL SWITCH] Restart on Monday")
    os.kill(os.getpid(), 9)


async def reset_weekly():
    db = SessionLocal()
    try:
        log_action(
            db,
            agent="kill_switch",
            platform="System",
            gig_title="Weekly Reset",
            action="New week started. Agent restarted. Goal reset to $700.",
            status="done",
        )
        db.commit()
        print("[RESET] New week started")
    finally:
        db.close()
