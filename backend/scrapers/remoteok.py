import requests

from backend.database import Gig, SessionLocal

GOOD_TAGS = [
    "writing",
    "copywriting",
    "content",
    "python",
    "backend",
    "developer",
    "marketing",
    "video",
    "design",
    "research",
]

BAD_TAGS = [
    "executive",
    "assistant",
    "manager",
    "director",
    "officer",
    "coordinator",
    "administrator",
    "supervisor",
    "recruiter",
    "hr",
    "human resources",
    "recreation",
    "construction",
    "aide",
    "chief of staff",
]


def scrape_remoteok():
    db = SessionLocal()
    found = 0
    try:
        response = requests.get("https://remoteok.com/api", headers={"User-Agent": "Mozilla/5.0 AgentX"}, timeout=15)
        response.raise_for_status()
        jobs = response.json()
        for job in jobs[1:] if isinstance(jobs, list) else []:
            title = job.get("position", "")
            tags = job.get("tags", []) or []
            title_lower = title.lower()
            tags_lower = str(tags).lower()
            if any(bad in title_lower for bad in BAD_TAGS):
                continue
            if any(bad in tags_lower for bad in BAD_TAGS):
                continue
            if not any(good in tags_lower or good in title_lower for good in GOOD_TAGS):
                continue
            existing = db.query(Gig).filter(Gig.gig_id == f"remoteok_{job.get('id')}").first()
            if existing:
                continue
            gig = Gig(
                gig_id=f"remoteok_{job.get('id')}",
                title=title[:240],
                platform="RemoteOK",
                budget=0,
                client=job.get("company", "remoteok_client"),
                status="skipped",
                description="RemoteOK is not used by AgentX semi-auto mode because it mostly lists jobs, not freelance gigs.",
                url=job.get("url", ""),
            )
            db.add(gig)
            db.commit()
            found += 1
    except Exception as exc:
        print(f"[REMOTEOK] Disabled: {exc}", flush=True)
    finally:
        db.close()
    return found
