import concurrent.futures
import re
import urllib.request
from uuid import uuid4

import feedparser

from backend.database import Gig, SessionLocal


UPWORK_FEEDS = [
    "https://www.upwork.com/ab/feed/jobs/rss?q=blog+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=copywriting&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=content+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=email+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=python+script&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=web+scraping&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=data+entry&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=social+media+content&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=product+description&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=article+writing&sort=recency",
]

GOOD_KEYWORDS = [
    "write", "writing", "blog", "article", "email", "copy", "content",
    "script", "python", "code", "description", "seo", "social",
    "marketing", "data", "research", "translation", "proofread", "edit",
]

BAD_KEYWORDS = [
    "manager", "director", "full time", "full-time", "salary", "benefits",
    "office", "onsite", "executive", "assistant", "coordinator", "hr",
    "construction", "healthcare", "nurse", "driver", "security", "supervisor",
]


def extract_budget(text):
    patterns = [
        r"Budget:\s*\$([0-9,]+)",
        r"Fixed.*?\$([0-9,]+)",
        r"\$([0-9]+)\s*[-–]\s*\$([0-9]+)",
        r"\$([0-9,]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text or "", re.IGNORECASE | re.DOTALL)
        if match:
            try:
                value = float(match.group(1).replace(",", ""))
                if 5 <= value <= 10000:
                    return value
            except Exception:
                pass
    return 35.0


def is_good_job(text):
    value = (text or "").lower()
    has_good = any(keyword in value for keyword in GOOD_KEYWORDS)
    has_bad = any(keyword in value for keyword in BAD_KEYWORDS)
    return has_good and not has_bad


def fetch_feed_safe(url):
    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "application/rss+xml,application/xml,text/xml",
            },
        )
        response = urllib.request.urlopen(request, timeout=10)
        content = response.read()
        feed = feedparser.parse(content)
        if getattr(feed, "bozo", False):
            print(f"[FEED WARN] {url[:50]}: {getattr(feed, 'bozo_exception', '')}", flush=True)
        if len(getattr(feed, "entries", [])) == 0:
            print(f"[FEED EMPTY] {url[:70]}", flush=True)
        return feed
    except Exception as exc:
        print(f"[FEED ERROR] {url[:50]}: {exc}", flush=True)
        return None


def scrape_upwork_rss():
    db = SessionLocal()
    found = 0
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            feeds = list(executor.map(fetch_feed_safe, UPWORK_FEEDS))

        for feed in feeds:
            if not feed:
                continue
            for entry in getattr(feed, "entries", []):
                title = entry.get("title", "")
                summary = entry.get("summary", "")
                link = entry.get("link", "")

                if not title or not is_good_job(f"{title} {summary}"):
                    continue
                if db.query(Gig).filter(Gig.title == title).first():
                    continue

                budget = extract_budget(f"{summary} {title}")
                gig_id = f"upwork_{uuid4().hex[:8]}"
                gig = Gig(
                    gig_id=gig_id,
                    job_id=gig_id,
                    title=title[:240],
                    platform="Upwork",
                    budget=budget,
                    client="upwork_client",
                    status="found",
                    description=summary[:4000] or title,
                    url=link,
                )
                db.add(gig)
                db.commit()
                found += 1
                print(f"[UPWORK] {title[:50]} ${budget}", flush=True)

        print(f"[UPWORK RSS] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[UPWORK ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()
