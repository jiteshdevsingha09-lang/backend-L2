from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from backend.blockchain.chain import get_block_number
from backend.blockchain.wallet import get_balance
from backend.config import settings
from backend.database import get_db, Gig, Transaction, AgentStatus, Payout, Wallet, AgentLog
from backend.gemini import GeminiWorker

router = APIRouter()
WEEKLY_GOAL = 700


class ChatRequest(BaseModel):
    message: str


def get_sunday_midnight():
    now = datetime.utcnow()
    days = (6 - now.weekday()) % 7
    if days == 0:
        days = 7
    sunday = now + timedelta(days=days)
    return sunday.replace(hour=23, minute=59, second=59, microsecond=0)


def serialize_job(gig: Gig):
    return {
        "id": gig.id,
        "gig_id": gig.gig_id,
        "title": gig.title,
        "platform": gig.platform,
        "budget": gig.budget or 0,
        "client": gig.client,
        "status": gig.status,
        "proposal_ready": bool(gig.proposal),
        "output_ready": bool(gig.output_path),
        "output_path": gig.output_path,
        "apply_url": gig.url,
        "url": gig.url,
        "description": gig.description,
        "created_at": gig.created_at.isoformat() + "Z" if gig.created_at else None,
    }


def _next_sunday_midnight():
    now = datetime.utcnow()
    days_ahead = (6 - now.weekday()) % 7
    next_sunday = now + timedelta(days=days_ahead)
    next_sunday = next_sunday.replace(hour=23, minute=59, second=59, microsecond=0)
    if next_sunday <= now:
        next_sunday += timedelta(days=7)
    return next_sunday


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    wallet = db.query(Wallet).first()
    payouts = db.query(Payout).order_by(Payout.received_at.desc()).all()
    gigs = db.query(Gig).order_by(Gig.created_at.desc()).limit(10).all()
    current_gig = (
        db.query(Gig)
        .filter(Gig.status.in_(["applied", "accepted", "completed"]))
        .first()
    )
    chain_wallet = get_balance()
    return {
        "deadline": _next_sunday_midnight().isoformat() + "Z",
        "weekly_goal": settings.WEEKLY_GOAL,
        "earned_usd": wallet.balance_usd if wallet else 0,
        "earned_eth": wallet.balance_eth if wallet else 0,
        "agent_status": {
            "platform": current_gig.platform if current_gig else "idle",
            "current_step": current_gig.status if current_gig else "waiting for gigs",
            "updated_at": datetime.utcnow().isoformat() + "Z",
        },
        "agent_platform": current_gig.platform if current_gig else "-",
        "current_work": current_gig.title if current_gig else "waiting for gigs",
        "block_number": get_block_number(),
        "wallet": {
            **chain_wallet,
            "balance_usd": wallet.balance_usd if wallet else 0,
            "balance_eth": wallet.balance_eth if wallet else 0,
            "usd": wallet.balance_usd if wallet else chain_wallet.get("usd", 0),
            "eth": wallet.balance_eth if wallet else chain_wallet.get("eth", 0),
        },
        "payouts": [
            {
                "platform": p.platform,
                "amount_usd": p.amount_usd,
                "status": p.status,
                "received_at": str(p.received_at),
            }
            for p in payouts
        ],
        "transactions": [
            {
                "title": g.title,
                "platform": g.platform,
                "amount": g.budget,
                "status": g.status,
            }
            for g in gigs
            if g.paid
        ],
    }


@router.get("/gigs")
def get_gigs(db: Session = Depends(get_db)):
    gigs = db.query(Gig).order_by(Gig.id.desc()).all()
    return [
        {
            "id": gig.id,
            "platform": gig.platform,
            "title": gig.title,
            "description": gig.description,
            "budget": gig.budget,
            "delivery_days": gig.delivery_days,
            "url": gig.url,
            "status": gig.status,
            "job_id": gig.gig_id or gig.job_id,
            "output_path": gig.output_path,
            "paid": gig.paid,
        }
        for gig in gigs
    ]


@router.get("/jobs/queue")
def jobs_queue(db: Session = Depends(get_db)):
    ready = (
        db.query(Gig)
        .filter(Gig.status.in_(["found", "applied", "ready_to_apply"]))
        .order_by(Gig.budget.desc())
        .limit(20)
        .all()
    )
    working = db.query(Gig).filter(Gig.status.in_(["accepted", "working"])).all()
    deliver = db.query(Gig).filter(Gig.status == "completed").all()
    delivered = db.query(Gig).filter(Gig.status == "delivered").all()
    paid = db.query(Gig).filter(Gig.paid == True).all()

    return {
        "ready_to_apply": [serialize_job(gig) for gig in ready if gig.proposal],
        "working": [serialize_job(gig) for gig in working],
        "ready_to_deliver": [serialize_job(gig) for gig in deliver],
        "delivered": [serialize_job(gig) for gig in delivered],
        "paid": [serialize_job(gig) for gig in paid],
        "total_found": len(ready),
        "total_working": len(working),
        "total_deliver": len(deliver),
    }


@router.post("/jobs/{gig_id}/mark-applied")
def mark_job_applied(gig_id: str, db: Session = Depends(get_db)):
    gig = db.query(Gig).filter(Gig.gig_id == gig_id).first()
    if not gig:
        raise HTTPException(status_code=404, detail="Job not found")
    if not gig.proposal:
        raise HTTPException(status_code=400, detail="Proposal is not ready yet")
    gig.status = "accepted"
    gig.accepted_at = datetime.utcnow()
    db.commit()
    db.refresh(gig)
    db.add(
        AgentLog(
            agent="user",
            platform=gig.platform,
            gig_title=gig.title,
            action=f"Marked applied: {gig.title}",
            status="done",
            amount=gig.budget,
        )
    )
    db.commit()
    return serialize_job(gig)


@router.post("/jobs/{gig_id}/mark-delivered")
def mark_job_delivered(gig_id: str, db: Session = Depends(get_db)):
    gig = db.query(Gig).filter(Gig.gig_id == gig_id).first()
    if not gig:
        raise HTTPException(status_code=404, detail="Job not found")
    if gig.status != "completed":
        raise HTTPException(status_code=400, detail="Work is not ready to deliver yet")
    gig.status = "delivered"
    gig.delivered_at = datetime.utcnow()
    db.commit()
    db.refresh(gig)
    db.add(
        AgentLog(
            agent="user",
            platform=gig.platform,
            gig_title=gig.title,
            action=f"Marked delivered: {gig.title}",
            status="done",
            amount=gig.budget,
        )
    )
    db.commit()
    return serialize_job(gig)


@router.get("/jobs/{gig_id}/proposal")
def get_job_proposal(gig_id: str, db: Session = Depends(get_db)):
    gig = db.query(Gig).filter(Gig.gig_id == gig_id).first()
    if not gig:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "gig_id": gig.gig_id,
        "title": gig.title,
        "platform": gig.platform,
        "budget": gig.budget or 0,
        "apply_url": gig.url,
        "proposal": gig.proposal or "",
    }


@router.get("/jobs/{gig_id}/output")
def get_job_output(gig_id: str, db: Session = Depends(get_db)):
    gig = db.query(Gig).filter(Gig.gig_id == gig_id).first()
    if not gig:
        raise HTTPException(status_code=404, detail="Job not found")
    content = ""
    if gig.output_path:
        path = Path(gig.output_path)
        if path.exists():
            content = path.read_text(encoding="utf-8")
    return {
        "gig_id": gig.gig_id,
        "title": gig.title,
        "platform": gig.platform,
        "budget": gig.budget or 0,
        "apply_url": gig.url,
        "output_path": gig.output_path,
        "delivery_message": gig.delivery_message or "",
        "output": content,
    }


@router.get("/agent/status")
def get_agent_status(db: Session = Depends(get_db)):
    status = db.query(AgentStatus).order_by(AgentStatus.updated_at.desc()).first()
    if not status:
        current_gig = (
            db.query(Gig)
            .filter(Gig.status.in_(["applied", "accepted", "completed"]))
            .first()
        )
        if current_gig:
            return {
                "platform": current_gig.platform,
                "current_step": current_gig.status,
                "current_work": current_gig.title,
                "updated_at": datetime.utcnow().isoformat() + "Z",
            }
        return {"platform": "idle", "current_step": "waiting"}
    return {
        "platform": status.platform,
        "current_step": status.current_step,
        "updated_at": status.updated_at.isoformat() + "Z",
    }


@router.get("/agent/live")
def get_agent_live(db: Session = Depends(get_db)):
    latest_log = db.query(AgentLog).order_by(AgentLog.time.desc()).first()
    active_log = latest_log if latest_log and latest_log.status == "running" else None
    current_gig = None
    if active_log and active_log.gig_title:
        current_gig = db.query(Gig).filter(Gig.title == active_log.gig_title).first()
    if not current_gig:
        current_gig = (
            db.query(Gig)
            .filter(Gig.status.in_(["found", "applied", "accepted", "completed"]))
            .order_by(Gig.created_at.desc())
            .first()
        )

    source = active_log or latest_log
    logs = db.query(AgentLog).order_by(AgentLog.time.desc()).limit(10).all()

    return {
        "is_running": bool(active_log),
        "platform": (source.platform if source else None) or (current_gig.platform if current_gig else "Idle"),
        "gig_title": (source.gig_title if source else None) or (current_gig.title if current_gig else "Scanning for new gigs"),
        "client": (source.client if source else None) or (current_gig.client if current_gig else None),
        "amount": (source.amount if source else None) or (current_gig.budget if current_gig else 0),
        "current_step": active_log.action if active_log else "Scanning for new gigs...",
        "agent_name": active_log.agent if active_log else (latest_log.agent if latest_log else "idle"),
        "status": active_log.status if active_log else "waiting",
        "log": [
            {
                "time": row.time.strftime("%H:%M:%S") if row.time else "",
                "agent": row.agent,
                "action": row.action,
                "status": row.status,
                "platform": row.platform,
                "gig": row.gig_title,
                "client": row.client,
                "amount": row.amount,
            }
            for row in logs
        ],
    }


@router.post("/agent/chat")
async def agent_chat(request: ChatRequest, db: Session = Depends(get_db)):
    question = request.message.strip()

    wallet = db.query(Wallet).first()
    earned = float(wallet.balance_usd or 0) if wallet else 0.0
    eth_bal = float(wallet.balance_eth or 0) if wallet else 0.0

    current_gig = (
        db.query(Gig)
        .filter(Gig.status.in_(["accepted", "working"]))
        .order_by(Gig.updated_at.desc() if hasattr(Gig, "updated_at") else Gig.created_at.desc())
        .first()
    )

    total_found = db.query(Gig).count()
    ready_apply = db.query(Gig).filter(Gig.status.in_(["found", "applied", "ready_to_apply"])).count()
    proposals = db.query(Gig).filter(Gig.proposal.isnot(None)).count()
    completed = db.query(Gig).filter(Gig.status == "completed").count()
    delivered = db.query(Gig).filter(Gig.status == "delivered").count()

    platform_counts = {}
    for platform, count in db.query(Gig.platform, Gig.id).all():
        if platform:
            platform_counts[platform] = platform_counts.get(platform, 0) + 1
    platform_text = ", ".join(f"{count} from {name}" for name, count in sorted(platform_counts.items())) or "No jobs found yet"

    logs = db.query(AgentLog).order_by(AgentLog.time.desc()).limit(5).all()
    log_text = "\n".join(f"- {log.agent}: {log.action}" for log in logs) or "- No recent activity yet"

    now = datetime.utcnow()
    days = (6 - now.weekday()) % 7 or 7
    deadline = now + timedelta(days=days)
    hours_left = max(0, (deadline - now).total_seconds() / 3600)

    payouts = db.query(Payout).order_by(Payout.received_at.desc()).limit(3).all()
    payout_text = "\n".join(f"- ${float(p.amount_usd or 0):.2f} from {p.platform}" for p in payouts) or "No payments yet"

    current_title = current_gig.title if current_gig else "scanning for new jobs"
    current_platform = current_gig.platform if current_gig else "all platforms"

    live_context = f"""
You are AgentX, an autonomous AI earning agent.
Answer the user question using ONLY this live data.
Be conversational, friendly and specific.
Keep answer under 100 words.

LIVE SYSTEM DATA RIGHT NOW:
- Earned this week: ${earned:.2f}
- ETH balance: {eth_bal:.6f}
- Weekly goal: $700
- Hours until deadline: {hours_left:.0f}h
- Total jobs found: {total_found}
- Jobs by platform: {platform_text}
- Jobs ready to apply: {ready_apply}
- Proposals written: {proposals}
- Work completed: {completed}
- Work delivered: {delivered}
- Current task: {current_title}
- Current platform: {current_platform}
- Recent payouts: {payout_text}
- Recent activity:
{log_text}

User question: {question}

Answer as AgentX speaking about yourself. Use "I" not "the agent".
"""

    try:
        worker = GeminiWorker()
        response = worker.model.generate_content(live_context)
        reply = (getattr(response, "text", "") or "").strip()
        if not reply:
            raise ValueError("Empty Gemini response")
    except Exception:
        reply = (
            f"Right now I am {('working on: ' + current_gig.title) if current_gig else 'scanning for new jobs'}. "
            f"I found {total_found} jobs total, with {ready_apply} ready to apply and {proposals} proposals written. "
            f"Earned ${earned:.2f} of my $700 weekly goal. {hours_left:.0f} hours left this week."
        )

    return {
        "reply": reply,
        "timestamp": str(datetime.utcnow()),
        "live_data": {
            "earned": earned,
            "jobs_found": total_found,
            "proposals": proposals,
            "hours_left": round(hours_left, 1),
        },
    }


@router.get("/kill-switch/status")
def kill_switch_status(db: Session = Depends(get_db)):
    wallet = db.query(Wallet).first()
    earned = float(wallet.balance_usd or 0) if wallet else 0
    deadline = get_sunday_midnight()
    now = datetime.utcnow()
    hours_left = max(0, (deadline - now).total_seconds() / 3600)
    pct = min((earned / WEEKLY_GOAL) * 100, 100)
    total_hours = 7 * 24
    elapsed = total_hours - hours_left
    time_pct = elapsed / total_hours

    if earned >= WEEKLY_GOAL:
        status = "goal_reached"
        color = "green"
    elif hours_left <= 0:
        status = "deadline_missed"
        color = "orange"
    elif time_pct > 0.5 and pct < 30:
        status = "warning"
        color = "orange"
    else:
        status = "on_track"
        color = "green"

    return {
        "status": status,
        "color": color,
        "earned": round(earned, 2),
        "goal": WEEKLY_GOAL,
        "percent": round(pct, 1),
        "hours_left": round(hours_left, 1),
        "deadline": str(deadline),
    }
