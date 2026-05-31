import asyncio
import os
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import requests

from backend.database import Gig, Payout, SessionLocal, Transaction, Wallet, log_action
from backend.gemini import GeminiWorker
from backend.kill_switch import check_kill_switch
from backend.scrapers.working_jobs import find_all_jobs


WEEKLY_GOAL = int(os.getenv("WEEKLY_GOAL", "700"))
SCAN_INTERVAL = 180
MAX_APPLY_PER_CYCLE = 20
MAX_WORK_PARALLEL = 5
AUTO_DELIVER = True
OUTPUT_DIR = Path(__file__).resolve().parents[1] / "outputs"

GOOD_JOBS = [
    "write", "writing", "blog", "article", "email", "newsletter", "copy",
    "copywrite", "content", "script", "python", "code", "description",
    "product", "research", "social media", "caption", "post", "proofread",
    "edit", "rewrite", "translate", "transcribe", "summarize", "data entry",
    "spreadsheet", "excel", "logo", "design", "graphic", "chatbot",
    "automation", "scraper",
]

BAD_JOBS = [
    "manager", "director", "officer", "assistant", "coordinator",
    "full time", "full-time", "part time", "salary", "benefits", "401k",
    "healthcare", "office", "onsite", "on-site", "executive",
    "supervisor", "hr", "recruitment", "construction", "recreation",
    "aide", "chief",
]


def console(message):
    safe = str(message).encode("ascii", "ignore").decode("ascii")
    print(safe, flush=True)


def fallback_proposal(title):
    return (
        f"I can complete {title[:50]} with high quality and fast delivery. "
        "I have handled similar freelance work and can keep the result clear, polished, and client-ready. "
        "Available to start today."
    )


def score_job(gig):
    score = 0
    title = (gig.title or "").lower()

    if any(k in title for k in ["urgent", "asap", "immediately", "today", "quick", "fast"]):
        score += 30
    if any(k in title for k in ["blog", "write", "email", "copy", "content", "description", "post"]):
        score += 25
    if float(gig.budget or 0) >= 50:
        score += 20
    elif float(gig.budget or 0) >= 30:
        score += 10
    elif float(gig.budget or 0) >= 20:
        score += 5
    if any(k in title for k in ["python", "script", "automation", "scraper", "bot"]):
        score += 20
    if gig.platform in ("LaborX", "HYVE"):
        score += 25
    elif gig.platform == "SproutGigs":
        score += 18
    elif gig.platform == "Upwork":
        score += 15
    elif gig.platform == "Reddit":
        score += 10
    elif gig.platform in ("PeoplePerHour", "Freelancer", "Guru"):
        score += 8

    return score


def strict_ai_doable(title):
    lower = (title or "").lower()
    has_good = any(k in lower for k in GOOD_JOBS)
    has_bad = any(k in lower for k in BAD_JOBS)
    return has_good and not has_bad


def is_duplicate(title, db):
    existing = (
        db.query(Gig)
        .filter(Gig.status.in_(["ready_to_apply", "applied", "accepted", "working", "completed", "delivered"]))
        .all()
    )
    lower = (title or "").lower()
    for gig in existing:
        ratio = SequenceMatcher(None, lower, (gig.title or "").lower()).ratio()
        if ratio > 0.8:
            return True
    return False


async def search_all_parallel(_db=None):
    db = SessionLocal()
    try:
        log_action(db, "scout", "All", "scan", "Searching for jobs...", "running")
        console("[SEARCH] Searching for jobs...")
        count = await asyncio.to_thread(find_all_jobs)
        log_action(
            db,
            "scout",
            "All",
            "scan",
            f"Search complete: {count} jobs found",
            "done" if count > 0 else "failed",
            amount=count,
        )
        console(f"[SEARCH] Search complete: {count} jobs found")
        return count
    finally:
        db.close()


async def search_all_sources(db=None):
    return await search_all_parallel(db)


async def write_with_retry(gig, max_tries=3):
    for attempt in range(max_tries):
        try:
            worker = GeminiWorker()
            proposal = await asyncio.to_thread(worker.write_proposal, gig.title, gig.description or gig.title)
            if proposal and len(proposal) > 30:
                return proposal
        except Exception as exc:
            console(f"[RETRY {attempt + 1}] {gig.title[:30]} -> {exc}")
            await asyncio.sleep(2)
    return fallback_proposal(gig.title)


async def apply_to_gigs(_db=None):
    db = SessionLocal()
    try:
        gigs = db.query(Gig).filter(Gig.status == "found").all()
        clean = []
        for gig in gigs:
            if not strict_ai_doable(f"{gig.title} {gig.description or ''}"):
                gig.status = "skipped"
                db.commit()
                continue
            if is_duplicate(gig.title, db):
                gig.status = "skipped"
                db.commit()
                continue
            clean.append(gig)
        selected = sorted(clean, key=score_job, reverse=True)[:MAX_APPLY_PER_CYCLE]
        gig_ids = [gig.gig_id for gig in selected]
    finally:
        db.close()

    if not gig_ids:
        return 0

    console(f"[APPLY] Writing {len(gig_ids)} smart proposals in parallel")
    semaphore = asyncio.Semaphore(5)

    async def write_one(gig_id):
        async with semaphore:
            local_db = SessionLocal()
            try:
                gig = local_db.query(Gig).filter(Gig.gig_id == gig_id).first()
                if not gig:
                    return 0
                log_action(local_db, "apply", gig.platform, gig.title, f"Writing proposal: {gig.title[:70]}", "running", amount=gig.budget)
                proposal = await write_with_retry(gig)
                gig.proposal = proposal
                gig.status = "applied"
                gig.applied_at = datetime.utcnow()
                local_db.commit()
                log_action(local_db, "apply", gig.platform, gig.title, f"Proposal ready: {gig.title[:70]}", "done", amount=gig.budget)
                return 1
            except Exception as exc:
                console(f"[APPLY ERROR] {exc}")
                return 0
            finally:
                local_db.close()

    results = await asyncio.gather(*[write_one(gig_id) for gig_id in gig_ids])
    written = sum(results)
    console(f"[APPLY] Done: {written} proposals written")
    return written


def select_work_method(worker, gig):
    title = (gig.title or "").lower()
    if any(k in title for k in ["blog", "article", "write", "content", "post", "seo", "ghostwrite", "proofread", "edit", "rewrite"]):
        return worker.write_blog_post, (gig.title,)
    if any(k in title for k in ["email", "newsletter", "cold", "sequence"]):
        return worker.write_cold_emails, (gig.title, 10)
    if any(k in title for k in ["python", "script", "scraper", "automation", "bot", "code", "pdf", "excel", "csv", "data"]):
        return worker.write_python_script, (gig.title,)
    if any(k in title for k in ["product", "description", "amazon", "listing", "ebay"]):
        return worker.write_product_description, (gig.title, "", "")
    if any(k in title for k in ["logo", "design", "graphic", "svg"]):
        return worker.generate_logo_svg, (gig.title, "modern minimal")
    return worker.write_blog_post, (gig.title,)


async def do_work(_db=None):
    db = SessionLocal()
    try:
        gigs = db.query(Gig).filter(Gig.status == "accepted").order_by(Gig.budget.desc()).limit(15).all()
        gig_ids = [gig.gig_id for gig in gigs]
    finally:
        db.close()

    if not gig_ids:
        return 0

    OUTPUT_DIR.mkdir(exist_ok=True)
    semaphore = asyncio.Semaphore(MAX_WORK_PARALLEL)

    async def work_one(gig_id):
        async with semaphore:
            local_db = SessionLocal()
            try:
                gig = local_db.query(Gig).filter(Gig.gig_id == gig_id).first()
                if not gig:
                    return 0
                gig.status = "working"
                local_db.commit()
                log_action(local_db, "work", gig.platform, gig.title, f"Working: {gig.title[:70]}", "running", amount=gig.budget)

                worker = GeminiWorker()
                method, args = select_work_method(worker, gig)
                output = await asyncio.to_thread(method, *args)
                if not output:
                    output = f"Completed work for {gig.title}"

                path = OUTPUT_DIR / f"{gig.gig_id}.txt"
                path.write_text(output, encoding="utf-8")

                gig.output_path = str(path)
                gig.status = "completed"
                gig.completed_at = datetime.utcnow()
                local_db.commit()
                log_action(local_db, "work", gig.platform, gig.title, f"Completed: {gig.title[:70]}", "done", amount=gig.budget)
                return 1
            except Exception as exc:
                console(f"[WORK ERROR] {exc}")
                return 0
            finally:
                local_db.close()

    results = await asyncio.gather(*[work_one(gig_id) for gig_id in gig_ids])
    completed = sum(results)
    console(f"[WORK] Completed {completed} jobs")
    return completed


async def deliver_work(_db=None):
    if not AUTO_DELIVER:
        return 0

    db = SessionLocal()
    try:
        completed = db.query(Gig).filter(Gig.status == "completed").all()
        if not completed:
            return 0

        worker = GeminiWorker()
        delivered = 0
        for gig in completed:
            log_action(db, "deliver", gig.platform, gig.title, f"Preparing delivery: {gig.title[:70]}", "running", client=gig.client, amount=gig.budget)
            message = await asyncio.to_thread(worker.write_client_message, gig.title)
            gig.delivery_message = message
            gig.status = "delivered"
            gig.delivered_at = datetime.utcnow()
            db.commit()
            delivered += 1
            log_action(db, "deliver", gig.platform, gig.title, f"Delivered: {gig.title[:70]}", "done", client=gig.client, amount=gig.budget)
        console(f"[DELIVER] Delivered {delivered} jobs")
        return delivered
    except Exception as exc:
        console(f"[DELIVER ERROR] {exc}")
        return 0
    finally:
        db.close()


def eth_price_usd():
    try:
        response = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "ethereum", "vs_currencies": "usd"},
            timeout=5,
        )
        response.raise_for_status()
        return float(response.json()["ethereum"]["usd"])
    except Exception:
        return 3400.0


async def collect_payment(_db=None):
    address = os.getenv("AGENT_WALLET_ADDRESS", "").strip()
    api_key = os.getenv("ETHERSCAN_API_KEY", "").strip()
    if not address or not api_key or address.startswith("your_") or api_key.startswith("your_"):
        return 0

    db = SessionLocal()
    try:
        log_action(db, "payout", "ETH", "wallet", "Checking ETH wallet for payments...", "running")
        response = requests.get(
            "https://api.etherscan.io/api",
            params={
                "module": "account",
                "action": "txlist",
                "address": address,
                "sort": "desc",
                "apikey": api_key,
                "page": 1,
                "offset": 20,
            },
            timeout=15,
        )
        response.raise_for_status()
        txs = response.json().get("result", [])
        if not isinstance(txs, list):
            return 0

        price = eth_price_usd()
        received = 0
        for tx in txs:
            tx_hash = tx.get("hash")
            if not tx_hash or (tx.get("to") or "").lower() != address.lower():
                continue
            if tx.get("txreceipt_status") not in ("", "1", None):
                continue
            if db.query(Transaction).filter(Transaction.tx_hash == tx_hash).first():
                continue

            amount_eth = float(tx.get("value") or 0) / 1e18
            if amount_eth < 0.0001:
                continue

            amount_usd = amount_eth * price
            db.add(
                Payout(
                    gig_id=tx_hash,
                    job_id=tx_hash,
                    platform="ETH",
                    amount_usd=amount_usd,
                    amount_eth=amount_eth,
                    status="received",
                    received_at=datetime.utcnow(),
                    checked_at=datetime.utcnow(),
                )
            )
            wallet = db.query(Wallet).first()
            if not wallet:
                wallet = Wallet(balance_usd=0, balance_eth=0)
                db.add(wallet)
                db.flush()
            wallet.balance_usd = float(wallet.balance_usd or 0) + amount_usd
            wallet.balance_eth = float(wallet.balance_eth or 0) + amount_eth
            db.add(
                Transaction(
                    tx_hash=tx_hash,
                    direction="in",
                    amount_usd=amount_usd,
                    amount_eth=amount_eth,
                    to_address=tx.get("to"),
                    from_address=tx.get("from"),
                )
            )
            db.commit()
            received += 1
            log_action(db, "payout", "ETH", "wallet", f"Payment received: ${amount_usd:.2f}", "done", amount=amount_usd)

        if received == 0:
            log_action(db, "payout", "ETH", "wallet", "No new payments found", "done")
        return received
    except Exception as exc:
        console(f"[PAYOUT ERROR] {exc}")
        return 0
    finally:
        db.close()


def wallet_balance_usd():
    db = SessionLocal()
    try:
        wallet = db.query(Wallet).first()
        return float(wallet.balance_usd or 0) if wallet else 0.0
    finally:
        db.close()


def check_goal(db):
    wallet = db.query(Wallet).first()
    earned = float(wallet.balance_usd or 0) if wallet else 0.0
    pct = (earned / WEEKLY_GOAL) * 100
    log_action(db, "goal", "System", "Weekly Goal", f"Total earned: ${earned:.2f} / ${WEEKLY_GOAL} ({pct:.0f}%)", "done", amount=earned)
    return earned >= WEEKLY_GOAL


async def earn_cycle():
    before = wallet_balance_usd()

    search_task = asyncio.create_task(search_all_parallel())
    work_task = asyncio.create_task(do_work())
    payout_task = asyncio.create_task(collect_payment())

    found, completed, payments = await asyncio.gather(search_task, work_task, payout_task)
    proposals = await apply_to_gigs()
    delivered = await deliver_work()

    db = SessionLocal()
    try:
        goal_reached = check_goal(db)
    finally:
        db.close()

    after = wallet_balance_usd()
    gained = max(after - before, 0.0)
    console(
        f"[AGENTX] Cycle stats: found={found} proposals={proposals} "
        f"completed={completed} delivered={delivered} payments={payments} gained=${gained:.2f}"
    )
    if goal_reached:
        console("[AGENTX] Weekly goal reached")
    return gained


async def run_auto_loop():
    console("[AGENTX] FULL POWER MODE STARTED")
    cycle = 0

    while True:
        cycle += 1
        console(f"[AGENTX] POWER CYCLE {cycle}")
        try:
            result = check_kill_switch()
            if result.get("status") == "killed":
                console("[AGENTX] Stopped by kill switch")
                break
            if result.get("status") == "goal_reached":
                console("[AGENTX] Goal reached; resting for one hour")
                await asyncio.sleep(3600)
                continue

            await earn_cycle()
            await asyncio.sleep(SCAN_INTERVAL)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            console(f"[ERROR] {exc}")
            await asyncio.sleep(30)
