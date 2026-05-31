import asyncio
import os

import requests

from backend.database import Gig, SessionLocal
from backend.scrapers.upwork_rss import is_good_job


async def login_laborx(page):
    email = os.getenv("LABORX_EMAIL", "").strip()
    password = os.getenv("LABORX_PASSWORD", "")

    if not email or not password:
        print("[LABORX] No credentials saved", flush=True)
        return False

    try:
        await page.goto("https://laborx.com/login", timeout=15000)
        await asyncio.sleep(2)
        await page.fill('input[type="email"]', email)
        await asyncio.sleep(1)
        await page.fill('input[type="password"]', password)
        await asyncio.sleep(1)
        await page.click('button[type="submit"]')
        await asyncio.sleep(3)

        url = page.url.lower()
        if "dashboard" in url or "jobs" in url or "tasks" in url:
            print("[LABORX] Logged in", flush=True)
            return True

        account_marker = await page.query_selector("[href*='dashboard'], [class*='avatar'], [class*='account']")
        if account_marker:
            print("[LABORX] Logged in", flush=True)
            return True

        print("[LABORX] Login failed", flush=True)
        return False
    except Exception as exc:
        print(f"[LABORX LOGIN ERROR] {exc}", flush=True)
        return False


def _jobs_from_response(data):
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    return data.get("data", []) or data.get("tasks", []) or data.get("items", []) or []


def _budget(job):
    value = job.get("budget", 0) or job.get("price", 0) or job.get("amount", 0) or 30
    if isinstance(value, dict):
        value = value.get("amount", 0) or value.get("value", 0) or 30
    try:
        amount = float(value)
    except Exception:
        amount = 30.0
    return amount if amount >= 5 else 30.0


def scrape_laborx():
    db = SessionLocal()
    found = 0
    try:
        response = requests.get(
            "https://laborx.com/api/v2/tasks?limit=50&status=open",
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=15,
        )

        if response.status_code != 200:
            print(f"[LABORX] API returned {response.status_code} trying scrape", flush=True)
            return 0

        jobs = _jobs_from_response(response.json())
        for job in jobs:
            title = job.get("title", "") or job.get("name", "")
            description = job.get("description", "") or job.get("details", "") or title
            job_id = str(job.get("id", "") or job.get("_id", "") or job.get("slug", "") or title)

            if not title or not job_id:
                continue
            if not is_good_job(f"{title} {description}"):
                continue
            if db.query(Gig).filter(Gig.gig_id == f"laborx_{job_id}").first():
                continue

            budget = _budget(job)
            gig = Gig(
                gig_id=f"laborx_{job_id}",
                job_id=f"laborx_{job_id}",
                title=title[:240],
                platform="LaborX",
                budget=budget,
                client="laborx_client",
                status="found",
                description=str(description)[:4000],
                url=f"https://laborx.com/tasks/{job_id}",
            )
            db.add(gig)
            db.commit()
            found += 1
            print(f"[LABORX] {title[:50]} ${budget}", flush=True)

        print(f"[LABORX] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[LABORX ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()
