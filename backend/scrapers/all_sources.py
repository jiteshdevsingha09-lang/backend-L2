import concurrent.futures
import hashlib
import html
import re
from datetime import datetime
from difflib import SequenceMatcher

import feedparser
import requests

from backend.database import Gig, SessionLocal, log_action


FREE_RSS_FEEDS = [
    "https://www.upwork.com/ab/feed/jobs/rss?q=blog+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=copywriting&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=content+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=email+copywriting&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=article+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=technical+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=seo+writing&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=ghostwriting&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=python+script&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=web+scraping&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=automation&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=data+entry&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=chatgpt&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=social+media&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=instagram+content&sort=recency",
    "https://www.upwork.com/ab/feed/jobs/rss?q=linkedin+posts&sort=recency",
    "https://www.peopleperhour.com/freelance-jobs.rss",
    "https://www.indeed.com/rss?q=freelance+writing",
    "https://www.indeed.com/rss?q=python+freelance",
    "https://newyork.craigslist.org/search/cpg?format=rss&query=writing",
    "https://newyork.craigslist.org/search/cpg?format=rss&query=python",
]

REDDIT_SUBS = [
    "forhire",
    "freelance",
    "HireaWriter",
    "copywriting",
    "slavelabour",
    "WorkOnline",
    "Jobs4Bitcoins",
    "learnpython",
    "WriteForHire",
    "freelance_forhire",
]

GOOD_JOBS = [
    "write", "writing", "blog", "article", "email", "newsletter", "copy",
    "copywrite", "content", "script", "python", "code", "description",
    "product", "research", "social media", "caption", "post", "proofread",
    "edit", "rewrite", "translate", "transcribe", "summarize", "data entry",
    "spreadsheet", "excel", "logo", "design", "graphic", "chatbot",
    "automation", "scraper", "seo", "ghostwrite", "technical writing",
]

BAD_JOBS = [
    "manager", "director", "officer", "assistant", "coordinator",
    "full time", "full-time", "part time", "salary", "benefits", "401k",
    "healthcare", "office", "onsite", "on-site", "executive",
    "supervisor", "hr", "recruitment", "construction", "recreation",
    "aide", "chief", "spokesperson", "presenter", "audition",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AgentX/1.0"
}


def clean_text(value):
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def is_ai_doable(text):
    lower = (text or "").lower()
    return any(word in lower for word in GOOD_JOBS) and not any(word in lower for word in BAD_JOBS)


def extract_budget(text):
    patterns = [
        r"Budget:\s*\$([0-9,]+)",
        r"Fixed Price.*?\$([0-9,]+)",
        r"Est\.\s*Budget.*?\$([0-9,]+)",
        r"\$([0-9,]+)\s*[-–]\s*\$([0-9,]+)",
        r"\$([0-9,]+)",
        r"USD\s*([0-9,]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text or "", re.IGNORECASE | re.DOTALL)
        if match:
            amount = float(match.group(1).replace(",", ""))
            if 5 <= amount <= 5000:
                return max(amount, 20.0)
    return 0.0


def stable_id(prefix, value):
    digest = hashlib.sha1((value or f"{prefix}-{datetime.utcnow().isoformat()}").encode("utf-8")).hexdigest()
    return f"{prefix}_{digest[:12]}"


def is_duplicate_title(db, title):
    existing = db.query(Gig).filter(Gig.status.in_(["found", "ready_to_apply", "applied", "accepted", "working", "completed", "delivered"])).all()
    lower = (title or "").lower()
    for gig in existing:
        if SequenceMatcher(None, lower, (gig.title or "").lower()).ratio() > 0.86:
            return True
    return False


def save_public_job(db, *, platform, title, description="", url="", budget=0, client="client", external_id=None):
    title = clean_text(title)[:240]
    description = clean_text(description)[:4000]
    if not title or not is_ai_doable(f"{title} {description}"):
        return False

    job_key = external_id or url or f"{platform}:{title}"
    gig_id = stable_id(platform.lower().replace(" ", "_"), job_key)
    if db.query(Gig).filter(Gig.gig_id == gig_id).first():
        return False
    if url and db.query(Gig).filter(Gig.url == url).first():
        return False
    if is_duplicate_title(db, title):
        return False

    gig = Gig(
        gig_id=gig_id,
        job_id=gig_id,
        title=title,
        platform=platform,
        budget=float(budget or 0),
        client=client or f"{platform.lower()}_client",
        status="found",
        description=description or title,
        url=url or None,
    )
    db.add(gig)
    db.commit()
    log_action(db, "scout", platform, title, f"Found job: {title[:80]}", "done", client=gig.client, amount=gig.budget)
    return True


def fetch_feed(url):
    try:
        return feedparser.parse(url)
    except Exception:
        return None


def fetch_reddit(subreddit):
    try:
        response = requests.get(
            f"https://www.reddit.com/r/{subreddit}/new.json?limit=50&t=day",
            headers=HEADERS,
            timeout=10,
        )
        if response.status_code >= 400:
            return []
        return response.json().get("data", {}).get("children", [])
    except Exception:
        return []


def fetch_remoteok():
    try:
        response = requests.get("https://remoteok.com/api", headers=HEADERS, timeout=12)
        response.raise_for_status()
        jobs = response.json()
        items = []
        for job in jobs[1:] if isinstance(jobs, list) else []:
            title = job.get("position", "")
            tags = " ".join(job.get("tags") or [])
            if not is_ai_doable(f"{title} {tags}"):
                continue
            items.append({
                "platform": "RemoteOK",
                "title": title,
                "description": tags,
                "url": job.get("url") or "",
                "budget": 0,
                "client": job.get("company") or "remoteok_client",
                "external_id": str(job.get("id") or job.get("slug") or title),
            })
        return items
    except Exception:
        return []


def fetch_hacker_news():
    try:
        search = requests.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={"query": "Who is hiring", "tags": "story", "hitsPerPage": 5},
            headers=HEADERS,
            timeout=10,
        )
        search.raise_for_status()
        hits = search.json().get("hits", [])
        story = next((hit for hit in hits if "who is hiring" in (hit.get("title") or "").lower()), None)
        if not story:
            return []
        item_id = story.get("objectID")
        item = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json", headers=HEADERS, timeout=10).json()
        jobs = []
        for child_id in (item or {}).get("kids", [])[:80]:
            comment = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{child_id}.json", headers=HEADERS, timeout=8).json()
            text = clean_text((comment or {}).get("text", ""))
            first = text.split("|")[0].strip() or text[:90]
            if is_ai_doable(text):
                jobs.append({
                    "platform": "Hacker News",
                    "title": first[:160],
                    "description": text,
                    "url": f"https://news.ycombinator.com/item?id={child_id}",
                    "budget": 0,
                    "client": "hn_client",
                    "external_id": str(child_id),
                })
        return jobs
    except Exception:
        return []


def fetch_search_page(platform, url):
    try:
        response = requests.get(url, headers=HEADERS, timeout=12)
        if response.status_code >= 400:
            return []
        html_text = response.text
        matches = re.findall(r'href="([^"]+)".{0,240}?>([^<]{16,140})<', html_text, re.IGNORECASE | re.DOTALL)
        jobs = []
        for href, raw_title in matches[:80]:
            title = clean_text(raw_title)
            if not is_ai_doable(title):
                continue
            full_url = href if href.startswith("http") else url.rstrip("/") + "/" + href.lstrip("/")
            jobs.append({
                "platform": platform,
                "title": title,
                "description": title,
                "url": full_url,
                "budget": 0,
                "client": f"{platform.lower()}_client",
                "external_id": full_url,
            })
        return jobs
    except Exception:
        return []


def save_feed_entry(db, entry):
    title = entry.get("title", "")
    summary = entry.get("summary", "") or entry.get("description", "")
    link = entry.get("link", "")
    source = (entry.get("source", {}) or {}).get("title", "") or link
    platform = "Upwork"
    lower_link = (link or "").lower()
    lower_source = (source or "").lower()
    if "peopleperhour" in lower_link or "peopleperhour" in lower_source:
        platform = "PeoplePerHour"
    elif "indeed" in lower_link or "indeed" in lower_source:
        platform = "Indeed"
    elif "craigslist" in lower_link or "craigslist" in lower_source:
        platform = "Craigslist"
    elif "freelancer" in lower_link or "freelancer" in lower_source:
        platform = "Freelancer"
    elif "guru" in lower_link or "guru" in lower_source:
        platform = "Guru"
    return save_public_job(
        db,
        platform=platform,
        title=title,
        description=summary,
        url=link,
        budget=extract_budget(f"{title} {summary}"),
        client=f"{platform.lower()}_client",
        external_id=entry.get("id") or link or title,
    )


def save_reddit_job(db, post):
    data = post.get("data", {})
    title = data.get("title", "")
    text = data.get("selftext", "")
    lower = title.lower()
    if not any(tag in lower for tag in ["[hiring]", "hiring", "need", "looking for", "wanted", "[h]", "job"]):
        return False
    return save_public_job(
        db,
        platform="Reddit",
        title=title,
        description=text,
        url="https://reddit.com" + data.get("permalink", ""),
        budget=extract_budget(f"{title} {text}"),
        client=data.get("author") or "reddit_client",
        external_id=data.get("id") or title,
    )


def fetch_all_sources():
    db = SessionLocal()
    total = 0
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=24) as executor:
            feed_futures = [executor.submit(fetch_feed, url) for url in FREE_RSS_FEEDS]
            reddit_futures = [executor.submit(fetch_reddit, sub) for sub in REDDIT_SUBS]
            special_futures = [
                executor.submit(fetch_remoteok),
                executor.submit(fetch_hacker_news),
                executor.submit(fetch_search_page, "Freelancer", "https://www.freelancer.com/jobs/writing/"),
                executor.submit(fetch_search_page, "Guru", "https://www.guru.com/d/jobs/q/writing/"),
                executor.submit(fetch_search_page, "SimplyHired", "https://www.simplyhired.com/search?q=freelance+writing"),
            ]

            feeds = [future.result() for future in feed_futures]
            reddit_results = [future.result() for future in reddit_futures]
            special_results = [future.result() for future in special_futures]

        for feed in feeds:
            for entry in getattr(feed, "entries", []) if feed else []:
                if save_feed_entry(db, entry):
                    total += 1

        for posts in reddit_results:
            for post in posts:
                if save_reddit_job(db, post):
                    total += 1

        for jobs in special_results:
            for job in jobs:
                if save_public_job(db, **job):
                    total += 1

        log_action(db, "scout", "All Sources", "scan", f"Boost scan complete: {total} jobs found", "done", amount=total)
        print(f"[BOOST] Found {total} total jobs", flush=True)
        return total
    except Exception as exc:
        log_action(db, "scout", "All Sources", "scan", f"Boost scan failed: {exc}", "failed")
        print(f"[BOOST ERROR] {exc}", flush=True)
        return total
    finally:
        db.close()
