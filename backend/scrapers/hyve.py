import asyncio
import re

from playwright.async_api import async_playwright

from backend.database import Gig, SessionLocal, log_action


AI_KEYWORDS = [
    "write", "blog", "copy", "content", "email", "code", "python",
    "script", "design", "research", "data", "seo", "marketing",
    "automation", "scraper", "article", "description",
]


def _budget(text):
    match = re.search(r"[\d.]+", text or "")
    return float(match.group()) if match else 0.0


async def scrape_hyve():
    db = SessionLocal()
    found = 0
    browser = None
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = await browser.new_page()
            await page.set_extra_http_headers({"User-Agent": "Mozilla/5.0"})
            await page.goto("https://hyve.works/tasks", timeout=20000)
            await asyncio.sleep(3)

            tasks = await page.query_selector_all(".task-card, .job-card, [class*='task'], [class*='job']")
            for task in tasks[:30]:
                try:
                    title_el = await task.query_selector("h3, h2, .title, [class*='title'], a")
                    if not title_el:
                        continue
                    title = (await title_el.inner_text()).strip()
                    if len(title) < 8:
                        continue

                    card_text = (await task.inner_text()).strip()
                    if not any(keyword in card_text.lower() for keyword in AI_KEYWORDS):
                        continue

                    budget_el = await task.query_selector(".budget, .price, .reward, [class*='budget'], [class*='price'], [class*='reward']")
                    budget = _budget(await budget_el.inner_text()) if budget_el else _budget(card_text)
                    if budget < 5:
                        budget = 0.0

                    href = await title_el.get_attribute("href")
                    url = href if href and href.startswith("http") else f"https://hyve.works{href or '/tasks'}"

                    if db.query(Gig).filter(Gig.platform == "HYVE", Gig.title == title).first():
                        continue

                    gig_id = f"hyve_{abs(hash(url + title))}"
                    gig = Gig(
                        gig_id=gig_id,
                        job_id=gig_id,
                        title=title[:240],
                        platform="HYVE",
                        budget=budget,
                        client="hyve_client",
                        status="found",
                        description=card_text[:4000],
                        url=url,
                    )
                    db.add(gig)
                    db.commit()
                    found += 1
                    log_action(db, "scout", "HYVE", title, f"Found crypto escrow task: {title[:80]}", "done", client="hyve_client", amount=budget)
                    print(f"[HYVE] Found: {title[:50]} ${budget}", flush=True)
                except Exception:
                    continue

            print(f"[HYVE] Total: {found}", flush=True)
            return found
    except Exception as exc:
        print(f"[HYVE ERROR] {exc}", flush=True)
        return 0
    finally:
        if browser:
            try:
                await browser.close()
            except Exception:
                pass
        db.close()
