import asyncio
from datetime import datetime

from backend.database import SessionLocal, Gig, log_action, update_agent_status
from backend.gemini import GeminiWorker


async def run_apply():
    db = SessionLocal()
    update_agent_status(db, "apply", "Checking Dework and Gitcoin tasks")
    try:
        gigs = db.query(Gig).filter(Gig.status == "found").all()
        if not gigs:
            log_action(
                db,
                agent="apply_agent",
                platform="Dework/Gitcoin",
                gig_title="Found gigs",
                action="Waiting for new gigs to apply...",
                status="done",
            )
            return

        worker = GeminiWorker()
        for gig in gigs:
            log_action(
                db,
                agent="apply_agent",
                platform=gig.platform,
                gig_title=gig.title,
                action=f"Writing proposal for {gig.title}",
                status="running",
                client=gig.client,
                amount=gig.budget,
            )
            proposal = worker.write_proposal(gig.title, gig.description or gig.title)
            if not proposal:
                log_action(
                    db,
                    agent="apply_agent",
                    platform=gig.platform,
                    gig_title=gig.title,
                    action=f"Proposal failed - {gig.title}",
                    status="failed",
                    client=gig.client,
                    amount=gig.budget,
                )
                continue

            gig.proposal = proposal
            gig.status = "proposal_ready"
            gig.applied_at = datetime.utcnow()
            db.commit()
            log_action(
                db,
                agent="apply_agent",
                platform=gig.platform,
                gig_title=gig.title,
                action=f"Proposal ready - submit on {gig.platform}",
                status="done",
                client=gig.client,
                amount=gig.budget,
            )
            print(f"[APPLY] Proposal ready for {gig.platform}: {gig.title}", flush=True)
    finally:
        db.close()


def run():
    asyncio.run(run_apply())
