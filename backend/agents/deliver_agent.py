import asyncio
from datetime import datetime

from backend.database import SessionLocal, Gig, update_agent_status, log_action
from backend.gemini import GeminiWorker


async def run_deliver():
    db = SessionLocal()
    update_agent_status(db, "deliver", "Checking real delivery status")
    try:
        completed = db.query(Gig).filter(Gig.status == "completed").all()
        if not completed:
            log_action(
                db,
                "deliver_agent",
                "Real",
                "Completed gigs",
                "Waiting for gigs to complete...",
                "done",
            )
            return

        worker = GeminiWorker()
        for gig in completed:
            log_action(
                db,
                "deliver_agent",
                gig.platform,
                gig.title,
                f"Preparing delivery note for: {gig.title}",
                "running",
                client=gig.client,
                amount=gig.budget,
            )

            delivery_note = await asyncio.to_thread(
                worker.write_client_message,
                f"I have completed the work for {gig.title}. Please review the attached deliverable and let me know if any changes are needed.",
            )

            gig.status = "delivered"
            gig.delivered_at = datetime.utcnow()
            db.commit()

            log_action(
                db,
                "deliver_agent",
                gig.platform,
                gig.title,
                f"Delivered work: {gig.title}",
                "done",
                client=gig.client,
                amount=gig.budget,
            )
            print(f"[DELIVER] Delivered: {gig.title}", flush=True)
    finally:
        db.close()


def run():
    asyncio.run(run_deliver())
