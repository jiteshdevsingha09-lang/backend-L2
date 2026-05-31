import asyncio
import re
from datetime import datetime
from typing import List
from concurrent.futures import ThreadPoolExecutor

from playwright.async_api import async_playwright
from backend.database import SessionLocal, Gig, log_action


# Keywords for searching jobs that pay money
SEARCH_QUERIES = [
    "freelance writing jobs $100",
    "how to make money writing online 2024",
    "freelance python coding jobs",
    "get paid for content writing",
    "highest paying freelance jobs",
    "make money copywriting jobs",
    "freelance email marketing jobs",
    "get paid to write articles",
    "programming jobs remote pay",
    "how to earn money online quickly",
    "freelance automation jobs",
    "data entry work from home pay",
    "best paying freelance platforms",
    "make $500 a week freelancing",
]

# Platforms we look for in search results
TARGET_DOMAINS = [
    "upwork.com",
    "fiverr.com",
    "freelancer.com",
    "reddit.com/r/slavelabour",
    "reddit.com/r/forhire",
    "reddit.com/r/jobs",
    "taskrabbit.com",
    "guru.com",
    "peopleperhour.com",
    "jooble.org",
    "indeed.com",
    "flexjobs.com",
    "remoteok.com",
    "weworkremotely.com",
    "worknhire.com",
    "toptal.com",
    "99designs.com",
    "clarity.fm",
    "linkedin.com/jobs",
]

GOOD_KEYWORDS = [
    "write",
    "blog",
    "article",
    "email",
    "newsletter",
    "python",
    "code",
    "copywrite",
    "content",
    "automation",
    "scraper",
    "data",
    "tutorial",
    "guide",
    "freelance",
    "work",
    "earn",
    "pay",
    "get paid",
    "programming",
    "developer",
    "designer",
    "marketing",
    "social media",
]

BAD_KEYWORDS = [
    "manager",
    "director",
    "full-time",
    "salary",
    "office",
    "onsite",
    "executive",
    "apply now on indeed",
    "subscribe",
    "ad",
]


def is_quality_job(title: str, description: str = "") -> bool:
    """Filter jobs by quality indicators"""
    text = f"{title} {description}".lower()

    # Must have at least one good keyword
    has_good = any(keyword in text for keyword in GOOD_KEYWORDS)
    if not has_good:
        return False

    # Must not have bad keywords
    has_bad = any(keyword in text for keyword in BAD_KEYWORDS)
    if has_bad:
        return False

    return True


def extract_budget(text: str) -> float:
    """Extract budget from text"""
    if not text:
        return 35.0

    text = text.lower()

    patterns = [
        r"pay.*?\$([0-9,]+)",
        r"budget.*?\$([0-9,]+)",
        r"earn.*?\$([0-9,]+)",
        r"\$([0-9,]+)\s*[-–]\s*\$([0-9,]+)",
        r"\$([0-9,]+)(?:\s|,|\.)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                amount = float(match.group(1).replace(",", ""))
                if 5 <= amount <= 10000:
                    return amount
            except (ValueError, IndexError):
                pass

    return 35.0


async def scrape_google_search_async() -> int:
    """Scrape Google search results for job opportunities using Playwright"""
    db = SessionLocal()
    new_jobs = 0

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            )
            page = await context.new_page()

            for query in SEARCH_QUERIES:
                try:
                    # Google search
                    search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
                    await page.goto(search_url, wait_until="domcontentloaded", timeout=10000)
                    await page.wait_for_timeout(2000)  # Let JS render

                    # Extract search results
                    results = await page.locator("div.g").all()

                    for result in results[:8]:  # Top 8 results per query
                        try:
                            # Get title
                            title_elem = await result.locator("h3").first.text_content()
                            if not title_elem:
                                continue

                            # Get URL
                            link_elem = await result.locator("a").first.get_attribute("href")
                            if not link_elem or not link_elem.startswith("http"):
                                continue

                            # Get description
                            desc_elem = await result.locator("span.VwiC3b, div.s").first.text_content()
                            if not desc_elem:
                                desc_elem = ""

                            title = title_elem.strip()[:240]
                            description = desc_elem.strip()[:4000]
                            url = link_elem.strip()

                            # Check if it's from a target domain
                            is_target = any(domain in url for domain in TARGET_DOMAINS)
                            if not is_target:
                                continue

                            # Quality filter
                            if not is_quality_job(title, description):
                                continue

                            # Extract budget and platform
                            budget = extract_budget(f"{title} {description}")

                            # Determine platform
                            platform = "Google Search"
                            for domain in TARGET_DOMAINS:
                                if domain in url:
                                    platform = domain.split(".")[0].upper()
                                    break

                            # Create unique gig_id
                            gig_id = f"google_{hash(url) % 1000000:06d}"

                            # Check if already exists
                            existing = db.query(Gig).filter(Gig.gig_id == gig_id).first()
                            if existing:
                                continue

                            # Insert new gig
                            gig = Gig(
                                gig_id=gig_id,
                                title=title,
                                platform=platform,
                                budget=budget,
                                client="",
                                status="found",
                                description=description,
                                url=url,
                                created_at=datetime.utcnow(),
                            )
                            db.add(gig)
                            new_jobs += 1

                        except Exception as e:
                            print(f"[GOOGLE] Error parsing result: {e}")
                            continue

                except Exception as e:
                    print(f"[GOOGLE] Error searching '{query}': {e}")
                    continue

            await browser.close()

        db.commit()
        if new_jobs > 0:
            log_action(
                db,
                agent="scout_agent",
                platform="Google",
                gig_title=f"Bulk search: {len(SEARCH_QUERIES)} queries",
                action=f"Found {new_jobs} job opportunities",
                status="done",
            )

    except Exception as e:
        print(f"[GOOGLE SEARCH] Fatal error: {e}")
    finally:
        db.close()

    return new_jobs


def scrape_google_search() -> int:
    """Synchronous wrapper for Google search scraper"""
    try:
        # Run async function in new event loop
        new_count = asyncio.run(scrape_google_search_async())
        print(f"[GOOGLE SEARCH] ✓ Found {new_count} new job opportunities")
        return new_count
    except Exception as e:
        print(f"[GOOGLE SEARCH] ✗ Error: {e}")
        return 0
