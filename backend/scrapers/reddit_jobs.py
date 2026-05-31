import asyncio
import concurrent.futures
import os
import time

import requests

from backend.database import Gig, SessionLocal
from backend.scrapers.upwork_rss import extract_budget, is_good_job


SUBREDDITS = [
    "forhire",
    "slavelabour",
    "HireaWriter",
    "WorkOnline",
    "FreelanceWriters",
    "copywriting",
]


async def login_reddit(page):
    username = os.getenv("REDDIT_USERNAME", "").strip()
    password = os.getenv("REDDIT_PASSWORD", "")

    if not username or not password:
        print("[REDDIT] No credentials saved", flush=True)
        return False

    try:
        await page.goto("https://www.reddit.com/login", timeout=15000)
        await asyncio.sleep(2)
        await page.fill("#loginUsername", username)
        await asyncio.sleep(1)
        await page.fill("#loginPassword", password)
        await asyncio.sleep(1)
        await page.click('button[type="submit"]')
        await asyncio.sleep(3)
        print("[REDDIT] Logged in", flush=True)
        return True
    except Exception as exc:
        print(f"[REDDIT LOGIN ERROR] {exc}", flush=True)
        return False


def fetch_sub(subreddit):
    try:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": "AgentX:freelance-bot:v1.0 (by /u/agentx_bot)",
                "Accept": "application/json",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        response = session.get(
            f"https://www.reddit.com/r/{subreddit}/new.json?limit=50&raw_json=1",
            timeout=15,
        )
        if response.status_code == 200:
            return response.json().get("data", {}).get("children", [])
        if response.status_code == 429:
            print(f"[REDDIT] Rate limited on {subreddit}", flush=True)
            time.sleep(5)
            return []
        print(f"[REDDIT] {subreddit} returned {response.status_code}", flush=True)
        return []
    except Exception as exc:
        print(f"[REDDIT ERROR] {subreddit}: {exc}", flush=True)
        return []
    finally:
        time.sleep(1)


def scrape_reddit():
    db = SessionLocal()
    found = 0
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            all_posts = list(executor.map(fetch_sub, SUBREDDITS))

        for posts in all_posts:
            for post in posts:
                data = post.get("data", {})
                title = data.get("title", "")
                text = data.get("selftext", "")
                post_id = data.get("id", "")
                url = "https://reddit.com" + data.get("permalink", "")
                author = data.get("author", "reddit_client")

                hiring = any(keyword in title.lower() for keyword in ["[hiring]", "[h]", "hiring", "need", "looking"])
                if not hiring:
                    continue
                if not is_good_job(f"{title} {text}"):
                    continue
                if db.query(Gig).filter(Gig.gig_id == f"reddit_{post_id}").first():
                    continue

                budget = extract_budget(f"{title} {text}")
                gig = Gig(
                    gig_id=f"reddit_{post_id}",
                    job_id=f"reddit_{post_id}",
                    title=title[:200],
                    platform="Reddit",
                    budget=budget,
                    client=author,
                    status="found",
                    description=text[:4000] or title,
                    url=url,
                )
                db.add(gig)
                db.commit()
                found += 1
                print(f"[REDDIT] {title[:50]} ${budget}", flush=True)

        print(f"[REDDIT] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[REDDIT ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()
