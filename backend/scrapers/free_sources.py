import re
from uuid import uuid4

import feedparser
import requests

from backend.database import Gig, SessionLocal


GOOD = [
    "writing", "copywriting", "content", "python", "backend", "developer",
    "marketing", "research", "data", "design", "translation", "seo",
    "writer", "freelance", "contract", "automation", "scraper",
]

BAD = [
    "senior", "lead", "head", "chief", "vp", "director", "manager",
    "officer", "full time", "full-time", "recruiter", "hr",
]


def _has_good_text(text):
    value = (text or "").lower()
    return any(word in value for word in GOOD) and not any(word in value for word in BAD)


def _save_job(db, *, gig_id, title, platform, budget, client, url, description=""):
    if not title or not _has_good_text(f"{title} {description}"):
        return False
    if db.query(Gig).filter(Gig.gig_id == gig_id).first():
        return False
    if url and db.query(Gig).filter(Gig.url == url).first():
        return False

    gig = Gig(
        gig_id=gig_id,
        job_id=gig_id,
        title=title[:240],
        platform=platform,
        budget=float(budget or 0),
        client=client or f"{platform.lower()}_client",
        status="found",
        description=(description or title)[:4000],
        url=url,
    )
    db.add(gig)
    db.commit()
    return True


def scrape_remoteok():
    db = SessionLocal()
    found = 0
    try:
        response = requests.get(
            "https://remoteok.com/api",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
        )
        response.raise_for_status()
        jobs = response.json()

        for job in jobs[1:50] if isinstance(jobs, list) else []:
            title = job.get("position", "")
            tags = [str(tag).lower() for tag in job.get("tags", [])]
            company = job.get("company", "")
            job_id = str(job.get("id", "") or job.get("slug", "") or title)
            url = job.get("url", "") or f"https://remoteok.com/jobs/{job_id}"

            tag_ok = any(tag in GOOD for tag in tags)
            title_ok = _has_good_text(title)
            title_bad = any(word in title.lower() for word in BAD)
            if not (tag_ok or title_ok) or title_bad:
                continue

            salary = job.get("salary", "") or ""
            budget = 40.0
            match = re.search(r"\$(\d+)", str(salary))
            if match:
                value = float(match.group(1))
                budget = value / 160 if value > 1000 else value
            if budget < 10:
                budget = 40.0

            if _save_job(
                db,
                gig_id=f"rok_{job_id}",
                title=title,
                platform="RemoteOK",
                budget=round(budget, 2),
                client=company,
                url=url,
                description=" ".join(tags),
            ):
                found += 1
                print(f"[REMOTEOK] {title[:50]} ${budget:.0f}", flush=True)

        print(f"[REMOTEOK] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[REMOTEOK ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()


def scrape_hackernews():
    db = SessionLocal()
    found = 0
    try:
        response = requests.get(
            "https://hacker-news.firebaseio.com/v0/user/whoishiring/submitted.json",
            timeout=10,
        )
        response.raise_for_status()
        story_ids = response.json()[:5]

        for story_id in story_ids:
            story = requests.get(
                f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json",
                timeout=10,
            ).json()
            title = story.get("title", "")
            if "who is hiring" not in title.lower():
                continue

            for child_id in story.get("kids", [])[:80]:
                try:
                    comment = requests.get(
                        f"https://hacker-news.firebaseio.com/v0/item/{child_id}.json",
                        timeout=5,
                    ).json()
                    text = comment.get("text", "")
                    if not _has_good_text(text):
                        continue

                    first_line = text.split("<p>")[0]
                    job_title = (
                        first_line.replace("<b>", "")
                        .replace("</b>", "")
                        .replace("&amp;", "&")
                        .strip()[:150]
                    )

                    if _save_job(
                        db,
                        gig_id=f"hn_{child_id}",
                        title=job_title or "HN Developer Contract",
                        platform="HackerNews",
                        budget=50.0,
                        client="HN Poster",
                        url=f"https://news.ycombinator.com/item?id={child_id}",
                        description=text,
                    ):
                        found += 1
                except Exception:
                    continue

        print(f"[HN] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[HN ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()


def scrape_freelancer_rss():
    feeds = [
        "https://www.freelancer.com/jobs/writing-editing.rss",
        "https://www.freelancer.com/jobs/python.rss",
        "https://www.freelancer.com/jobs/data-entry.rss",
        "https://www.freelancer.com/jobs/content-writing.rss",
        "https://www.freelancer.com/jobs/copywriting.rss",
    ]
    db = SessionLocal()
    found = 0
    try:
        for feed_url in feeds:
            try:
                feed = feedparser.parse(feed_url)
                for entry in getattr(feed, "entries", [])[:10]:
                    title = entry.get("title", "")
                    link = entry.get("link", "")
                    summary = entry.get("summary", "")
                    if not _has_good_text(f"{title} {summary}"):
                        continue

                    budget = 30.0
                    match = re.search(r"\$(\d+)", summary)
                    if match:
                        budget = float(match.group(1))
                    if budget < 5:
                        budget = 30.0

                    if _save_job(
                        db,
                        gig_id=f"fl_{uuid4().hex[:8]}",
                        title=title,
                        platform="Freelancer",
                        budget=budget,
                        client="freelancer_client",
                        url=link,
                        description=summary,
                    ):
                        found += 1
                        print(f"[FREELANCER] {title[:50]} ${budget}", flush=True)
            except Exception as exc:
                print(f"[FL FEED ERROR] {exc}", flush=True)
                continue

        print(f"[FREELANCER] Total: {found}", flush=True)
        return found
    except Exception as exc:
        print(f"[FREELANCER ERROR] {exc}", flush=True)
        return 0
    finally:
        db.close()
