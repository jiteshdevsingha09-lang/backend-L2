import asyncio
import os
from datetime import datetime

from backend.database import SessionLocal, Gig, update_agent_status, log_action
from backend.gemini import GeminiWorker


async def run_work():
    db = SessionLocal()
    update_agent_status(db, "work", "completing jobs")
    try:
        accepted = db.query(Gig).filter(Gig.status == "accepted").all()
        if not accepted:
            log_action(
                db,
                "work_agent",
                "Real",
                "Accepted gigs",
                "Waiting for accepted gigs...",
                "done",
            )
            return
        worker = GeminiWorker()
        for gig in accepted:
            log_action(
                db,
                "work_agent",
                gig.platform,
                gig.title,
                f"Generating real work for: {gig.title}",
                "running",
                client=gig.client,
                amount=gig.budget,
            )

            title_lower = gig.title.lower()
            if "blog" in title_lower or "article" in title_lower or "write" in title_lower:
                output = await asyncio.to_thread(worker.write_blog_post, gig.title)
            elif "email" in title_lower:
                output = await asyncio.to_thread(worker.write_cold_emails, gig.title, 10, "book sales calls")
            elif "python" in title_lower or "script" in title_lower or "scraper" in title_lower:
                output = await asyncio.to_thread(worker.write_python_script, gig.title)
            elif "logo" in title_lower or "svg" in title_lower:
                output = await asyncio.to_thread(worker.generate_logo_svg, gig.title, "modern minimal")
            elif "product" in title_lower or "description" in title_lower:
                output = await asyncio.to_thread(worker.write_product_description, gig.title, "", "")
            else:
                output = await asyncio.to_thread(worker.write_blog_post, gig.title)

            log_action(
                db,
                "work_agent",
                gig.platform,
                gig.title,
                "Saving completed work output",
                "running",
                client=gig.client,
                amount=gig.budget,
            )

            os.makedirs("outputs", exist_ok=True)
            output_path = f"outputs/{gig.gig_id}.txt"
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(output)

            gig.status = "completed"
            gig.output_path = output_path
            gig.completed_at = datetime.utcnow()
            db.commit()

            log_action(
                db,
                "work_agent",
                gig.platform,
                gig.title,
                f"Real work completed: {gig.title}",
                "done",
                client=gig.client,
                amount=gig.budget,
            )
            print(f"[WORK] Completed: {gig.title}", flush=True)
    finally:
        db.close()


def run():
    asyncio.run(run_work())
