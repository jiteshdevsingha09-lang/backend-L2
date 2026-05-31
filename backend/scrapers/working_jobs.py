import html
import re
import time
import urllib.request
from uuid import uuid4

import feedparser
import requests

try:
    from backend.database import Gig, SessionLocal, init_db
except ImportError:
    from database import Gig, SessionLocal, init_db


GOOD_KEYWORDS = [
    "write", "writing", "blog", "article", "email", "copy", "content",
    "script", "python", "code", "description", "seo", "social",
    "marketing", "data", "research", "translation", "proofread", "edit",
    "design", "automation", "scraper", "spreadsheet", "excel",
]

BAD_KEYWORDS = [
    "manager", "director", "full time", "full-time", "salary", "office",
    "onsite", "executive", "senior lead", "construction", "healthcare",
    "driver", "assistant", "coordinator", "human resources", "hr",
    "recruiter", "operator", "electrician", "merchandising", "field",
    "coach", "wellness", "support specialist", "private equity",
    "associate", "chief", "vp", "head of",
]


def is_good(title):
    t = (title or "").lower()
    return any(k in t for k in GOOD_KEYWORDS) and not any(k in t for k in BAD_KEYWORDS)


def get_budget(text):
    patterns = [
        r"Budget:\s*\$([0-9,]+)",
        r"Fixed.*?\$([0-9,]+)",
        r"\$([0-9,]+)\s*[-–]\s*\$([0-9,]+)",
        r"\$([0-9,]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, str(text), re.IGNORECASE)
        if not match:
            continue
        try:
            value = float(match.group(1).replace(",", ""))
            if 5 <= value <= 5000:
                return value
        except ValueError:
            continue
    return 30.0


def is_good_text(text):
    return is_good(text)


def save_job(db, gig_id, title, platform, budget, url, check_text=None):
    title = (title or "").strip()
    text_to_check = check_text or title
    if not title or not is_good_text(text_to_check):
        return False

    existing = db.query(Gig).filter(Gig.gig_id == gig_id).first()
    if existing:
        return False

    duplicate_title = db.query(Gig).filter(Gig.title == title[:200]).first()
    if duplicate_title:
        return False

    gig = Gig(
        gig_id=gig_id,
        title=title[:200],
        platform=platform,
        budget=float(budget or 30.0),
        client=f"{platform}_client",
        status="found",
        url=url or None,
        description="",
    )
    if hasattr(gig, "apply_url"):
        gig.apply_url = url or ""
    db.add(gig)
    db.commit()
    print(f"[{platform}] {title[:50]} ${float(budget or 30.0):.2f}", flush=True)
    return True


def from_remoteok(db):
    found = 0
    try:
        response = requests.get(
            "https://remoteok.com/api",
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
            },
            timeout=15,
        )
        response.raise_for_status()
        jobs = response.json()
        if not isinstance(jobs, list):
            print("[REMOTEOK ERROR] Unexpected response format", flush=True)
            return 0

        for job in jobs[1:50]:
            if not isinstance(job, dict):
                continue
            title = job.get("position", "")
            tags = " ".join(job.get("tags", []) or [])
            job_id = str(job.get("id", "") or uuid4().hex[:8])
            url = job.get("url", "") or f"https://remoteok.com/remote-jobs/{job_id}"
            budget = get_budget(job.get("salary", ""))
            if budget > 5000:
                budget = 40.0
            if save_job(db, f"rok_{job_id}", title, "RemoteOK", budget, url, check_text=f"{title} {tags}"):
                found += 1
    except Exception as exc:
        print(f"[REMOTEOK ERROR] {exc}", flush=True)
    print(f"[RemoteOK] Total: {found}", flush=True)
    return found


def from_reddit(db):
    found = 0
    subs = ["forhire", "slavelabour", "HireaWriter", "WorkOnline"]
    headers = {
        "User-Agent": "AgentX:bot:v1.0 (freelance job finder)",
        "Accept": "application/json",
    }

    for sub in subs:
        try:
            time.sleep(2)
            response = requests.get(
                f"https://www.reddit.com/r/{sub}/new.json?limit=25&raw_json=1",
                headers=headers,
                timeout=15,
            )
            if response.status_code != 200:
                print(f"[REDDIT {sub}] HTTP {response.status_code}", flush=True)
                continue

            posts = response.json().get("data", {}).get("children", [])
            for post in posts:
                data = post.get("data", {})
                title = data.get("title", "")
                text = data.get("selftext", "")
                post_id = data.get("id", "")
                url = "https://reddit.com" + data.get("permalink", "")
                lower_title = title.lower()

                if not any(h in lower_title for h in ["[hiring]", "[h]", "hiring", "need"]):
                    continue

                budget = get_budget(f"{title} {text}")
                if save_job(db, f"red_{post_id}", title, "Reddit", budget, url):
                    found += 1
        except Exception as exc:
            print(f"[REDDIT {sub}] {exc}", flush=True)

    print(f"[Reddit] Total: {found}", flush=True)
    return found


def strip_html(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def from_hackernews(db):
    found = 0
    try:
        search = requests.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={"query": "Who is hiring?", "tags": "story", "hitsPerPage": 5},
            timeout=15,
        )
        search.raise_for_status()
        hits = search.json().get("hits", [])
        story_id = ""
        for hit in hits:
            title = hit.get("title", "")
            if "who is hiring" in title.lower():
                story_id = str(hit.get("objectID", ""))
                break
        if not story_id:
            print("[HN ERROR] No Who is Hiring thread found", flush=True)
            return 0

        item = requests.get(
            f"https://hn.algolia.com/api/v1/items/{story_id}",
            timeout=20,
        )
        item.raise_for_status()
        comments = item.json().get("children", [])[:60]

        for comment in comments:
            try:
                text = strip_html(comment.get("text", ""))
                comment_id = str(comment.get("id", ""))
                if not text or not comment_id:
                    continue

                lower = text.lower()
                if not any(k in lower for k in ["remote", "freelance", "contract", "part-time", "part time"]):
                    continue

                first_line = text.split("|")[0].split(". ")[0].strip()
                title_text = first_line[:150] or "HackerNews contract role"
                url = f"https://news.ycombinator.com/item?id={comment_id}"
                if save_job(
                    db,
                    f"hn_{comment_id}",
                    title_text,
                    "HackerNews",
                    50.0,
                    url,
                    check_text=text,
                ):
                    found += 1
            except Exception:
                continue
    except Exception as exc:
        print(f"[HN ERROR] {exc}", flush=True)

    print(f"[HackerNews] Total: {found}", flush=True)
    return found


def from_freelancer(db):
    found = 0
    feeds = [
        "https://www.freelancer.com/jobs/writing-editing.rss",
        "https://www.freelancer.com/jobs/python.rss",
        "https://www.freelancer.com/jobs/data-entry-keying.rss",
        "https://www.freelancer.com/jobs/content-writing.rss",
        "https://www.freelancer.com/jobs/copywriting.rss",
        "https://www.freelancer.com/jobs/research.rss",
    ]

    for url in feeds:
        try:
            feed = feedparser.parse(url)
            if getattr(feed, "bozo", False):
                print(f"[FREELANCER FEED] {url} parse warning: {feed.bozo_exception}", flush=True)
            for entry in feed.entries[:12]:
                title = entry.get("title", "")
                link = entry.get("link", "")
                summary = entry.get("summary", "")
                budget = get_budget(summary + title)
                stable_id = entry.get("id") or entry.get("guid") or link or uuid4().hex[:8]
                gig_id = f"fl_{abs(hash(stable_id))}"
                if save_job(db, gig_id, title, "Freelancer", budget, link):
                    found += 1
        except Exception as exc:
            print(f"[FREELANCER] {exc}", flush=True)

    print(f"[Freelancer] Total: {found}", flush=True)
    return found


def from_upwork(db):
    found = 0
    feeds = [
        "https://www.upwork.com/ab/feed/jobs/rss?q=blog+writing",
        "https://www.upwork.com/ab/feed/jobs/rss?q=python+script",
        "https://www.upwork.com/ab/feed/jobs/rss?q=email+copywriting",
        "https://www.upwork.com/ab/feed/jobs/rss?q=content+writing",
        "https://www.upwork.com/ab/feed/jobs/rss?q=data+entry",
    ]

    for url in feeds:
        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "application/rss+xml,application/xml,text/xml,*/*",
                },
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                content = response.read()
            feed = feedparser.parse(content)
            if not feed.entries:
                print(f"[UPWORK] Empty feed: {url}", flush=True)
            for entry in feed.entries[:8]:
                title = entry.get("title", "")
                link = entry.get("link", "")
                summary = entry.get("summary", "")
                budget = get_budget(summary + title)
                stable_id = entry.get("id") or entry.get("guid") or link or uuid4().hex[:8]
                gig_id = f"upw_{abs(hash(stable_id))}"
                if save_job(db, gig_id, title, "Upwork", budget, link):
                    found += 1
        except Exception as exc:
            print(f"[UPWORK] {exc}", flush=True)

    print(f"[Upwork] Total: {found}", flush=True)
    return found


def from_peopleperhour(db):
    found = 0
    feeds = [
        "https://www.peopleperhour.com/freelance-jobs.rss",
        "https://www.peopleperhour.com/freelance-writing-jobs.rss",
        "https://www.peopleperhour.com/freelance-python-jobs.rss",
    ]

    for url in feeds:
        try:
            feed = feedparser.parse(url)
            if not feed.entries:
                print(f"[PPH] Empty feed: {url}", flush=True)
            for entry in feed.entries[:15]:
                title = entry.get("title", "")
                link = entry.get("link", "")
                summary = entry.get("summary", "")
                budget = get_budget(summary + title)
                stable_id = entry.get("id") or entry.get("guid") or link or uuid4().hex[:8]
                gig_id = f"pph_{abs(hash(stable_id))}"
                if save_job(db, gig_id, title, "PeoplePerHour", budget, link):
                    found += 1
        except Exception as exc:
            print(f"[PPH ERROR] {exc}", flush=True)

    print(f"[PeoplePerHour] Total: {found}", flush=True)
    return found


def find_all_jobs():
    init_db()
    db = SessionLocal()
    total = 0
    try:
        print("\n[JOBS] Starting job search...", flush=True)
        print("[JOBS] Enabled sources: RemoteOK, HackerNews", flush=True)
        total += from_remoteok(db)
        total += from_hackernews(db)
        print(f"\n[JOBS] Total found: {total}", flush=True)
        return total
    finally:
        db.close()
