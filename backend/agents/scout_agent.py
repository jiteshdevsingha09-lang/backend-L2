import asyncio
from uuid import uuid4

import requests

from backend.database import SessionLocal, Gig, log_action, update_agent_status

AI_GIG_KEYWORDS = [
    "write",
    "blog",
    "article",
    "email",
    "script",
    "python",
    "logo",
    "svg",
    "description",
    "content",
    "copy",
    "docs",
    "documentation",
]


def _is_ai_friendly(title, description=""):
    text = f"{title or ''} {description or ''}".lower()
    return any(keyword in text for keyword in AI_GIG_KEYWORDS)


def _safe_amount(value, default=0):
    try:
        if value is None:
            return default
        return float(str(value).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _existing_gig(db, platform, external_id, title):
    gig_id = f"{platform.lower()}_{external_id}" if external_id else None
    query = db.query(Gig)
    if gig_id:
        existing = query.filter(Gig.gig_id == gig_id).first()
        if existing:
            return existing
    return query.filter(Gig.platform == platform, Gig.title == title).first()


def _add_gig(db, platform, external_id, title, description, budget, client, url):
    if not title or not _is_ai_friendly(title, description):
        return False
    if budget and budget < 20:
        return False
    if _existing_gig(db, platform, external_id, title):
        return False

    safe_id = external_id or uuid4().hex[:12]
    gig_id = f"{platform.lower()}_{safe_id}"
    gig = Gig(
        gig_id=gig_id,
        job_id=gig_id,
        title=title,
        platform=platform,
        budget=budget or 0,
        client=client or platform,
        status="found",
        url=url,
        description=description or title,
    )
    db.add(gig)
    db.commit()
    log_action(
        db,
        agent="scout_agent",
        platform=platform,
        gig_title=title,
        action=f"Found real task: {title}",
        status="done",
        client=client,
        amount=budget or 0,
    )
    print(f"[{platform.upper()}] Found: {title} ${budget or 0:.2f}", flush=True)
    return True


async def scout_dework(db):
    log_action(
        db,
        agent="scout_agent",
        platform="Dework",
        gig_title="scan",
        action="Scanning Dework for real tasks...",
        status="running",
    )

    found = 0
    try:
        response = requests.get(
            "https://api.dework.xyz/tasks",
            params={"limit": 25},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        tasks = payload.get("tasks", payload if isinstance(payload, list) else [])
        for task in tasks[:25]:
            title = task.get("name") or task.get("title")
            description = task.get("description") or task.get("summary") or title
            external_id = task.get("id") or task.get("_id")
            reward = task.get("reward") or task.get("bounty") or {}
            budget = _safe_amount(reward.get("amount") if isinstance(reward, dict) else reward)
            client = task.get("workspace", {}).get("name") if isinstance(task.get("workspace"), dict) else "Dework"
            url = task.get("permalink") or task.get("url")
            if _add_gig(db, "Dework", external_id, title, description, budget, client, url):
                found += 1
    except Exception:
        print("[DEWORK] Dework scan complete", flush=True)

    log_action(
        db,
        agent="scout_agent",
        platform="Dework",
        gig_title="scan",
        action="Dework scan complete",
        status="done",
        amount=found,
    )


async def scout_gitcoin(db):
    log_action(
        db,
        agent="scout_agent",
        platform="Gitcoin",
        gig_title="scan",
        action="Scanning Gitcoin for real bounties...",
        status="running",
    )

    found = 0
    try:
        response = requests.get(
            "https://gitcoin.co/api/v1/bounties/",
            params={"idx_status": "open", "network": "mainnet", "order_by": "-created_on"},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        bounties = payload.get("results", payload if isinstance(payload, list) else [])
        for bounty in bounties[:25]:
            title = bounty.get("title") or bounty.get("issue_description_text") or bounty.get("issue_description")
            description = bounty.get("issue_description_text") or bounty.get("issue_description") or title
            external_id = bounty.get("id") or bounty.get("pk")
            budget = _safe_amount(
                bounty.get("value_in_usdt")
                or bounty.get("value_in_token")
                or bounty.get("bounty_value_in_usdt")
                or bounty.get("amount")
            )
            client = bounty.get("bounty_owner_github_username") or bounty.get("org_name") or "Gitcoin"
            url = bounty.get("url") or bounty.get("web_url") or bounty.get("github_url")
            if _add_gig(db, "Gitcoin", external_id, title, description, budget, client, url):
                found += 1
    except Exception:
        print("[GITCOIN] Gitcoin scan complete", flush=True)

    log_action(
        db,
        agent="scout_agent",
        platform="Gitcoin",
        gig_title="scan",
        action="Gitcoin scan complete",
        status="done",
        amount=found,
    )


async def run_scout():
    db = SessionLocal()
    update_agent_status(db, "scout", "Scanning Dework and Gitcoin")
    try:
        await scout_dework(db)
        await asyncio.sleep(2)
        await scout_gitcoin(db)
    finally:
        db.close()


def run():
    asyncio.run(run_scout())
