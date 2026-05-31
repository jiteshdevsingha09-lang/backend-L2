import asyncio
import re

from playwright.async_api import async_playwright

from backend.database import Gig, SessionLocal, log_action


AI_KEYWORDS = [
    "write", "writing", "blog", "article", "email", "copy", "content",
    "data", "social", "marketing", "seo", "review", "description",
    "research", "design", "post", "comment", "transcribe",
]


def _pay(text):
    match = re.search(r"[\d.]+", text or "")
    return float(match.group()) if match else 0.0


async def scrape_sproutgigs():
    db = SessionLocal()
    found = 0
    browser = None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = await browser.new_page()
            await page.set_extra_http_headers({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            await page.goto("https://sproutgigs.com/jobs", timeout=20000)
            await asyncio.sleep(3)

            jobs = await page.query_selector_all(".job-item, .task-item, [class*='job'], [class*='task']")
            for job in jobs[:40]:
                try:
                    title_el = await job.query_selector("h3, h4, .title, a, [class*='title']")
                    if not title_el:
                        continue
                    title = (await title_el.inner_text()).strip()
                    if len(title) < 8:
                        continue

                    text = (await job.inner_text()).strip()
                    if not any(keyword in f"{title} {text}".lower() for keyword in AI_KEYWORDS):
                        continue

                    pay_el = await job.query_selector(".pay, .price, .amount, [class*='pay'], [class*='price'], [class*='amount']")
                    budget = _pay(await pay_el.inner_text()) if pay_el else _pay(text)
                    if budget < 0.5:
                        continue

                    href = await title_el.get_attribute("href")
                    url = href if href and href.startswith("http") else f"https://sproutgigs.com{href or '/jobs'}"
                    if db.query(Gig).filter(Gig.platform == "SproutGigs", Gig.title == title).first():
                        continue

                    gig_id = f"sprout_{abs(hash(url + title))}"
                    gig = Gig(
                        gig_id=gig_id,
                        job_id=gig_id,
                        title=title[:240],
                        platform="SproutGigs",
                        budget=budget,
                        client="sproutgigs",
                        status="found",
                        description=text[:4000],
                        url=url,
                    )
                    db.add(gig)
                    db.commit()
                    found += 1
                    log_action(db, "scout", "SproutGigs", title, f"Found crypto microtask: {title[:80]}", "done", client="sproutgigs", amount=budget)
                    print(f"[SPROUT] Found: {title[:50]} ${budget}", flush=True)
                except Exception:
                    continue

            print(f"[SPROUT] Total: {found}", flush=True)
            return found
    except Exception as exc:
        print(f"[SPROUT ERROR] {exc}", flush=True)
        return 0
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass
        db.close()
