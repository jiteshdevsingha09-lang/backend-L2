import feedparser
import requests

print("Testing scrapers...\n")

# Test 1 RemoteOK
try:
    r = requests.get(
        "https://remoteok.com/api",
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=10,
    )
    jobs = r.json()
    print(f"RemoteOK: {len(jobs)} jobs OK")
except Exception as e:
    print(f"RemoteOK: FAILED {e}")

# Test 2 Reddit
try:
    r = requests.get(
        "https://www.reddit.com/r/forhire/new.json?limit=10",
        headers={"User-Agent": "AgentX:v1.0"},
        timeout=10,
    )
    posts = r.json()["data"]["children"]
    print(f"Reddit: {len(posts)} posts OK")
except Exception as e:
    print(f"Reddit: FAILED {e}")

# Test 3 Upwork RSS
try:
    feed = feedparser.parse(
        "https://www.upwork.com/ab/feed/jobs/rss"
        "?q=blog+writing&sort=recency"
    )
    print(f"Upwork RSS: {len(feed.entries)} jobs OK")
except Exception as e:
    print(f"Upwork RSS: FAILED {e}")

# Test 4 Freelancer RSS
try:
    feed = feedparser.parse("https://www.freelancer.com/jobs/writing.rss")
    print(f"Freelancer: {len(feed.entries)} jobs OK")
except Exception as e:
    print(f"Freelancer: FAILED {e}")

# Test 5 HackerNews
try:
    r = requests.get(
        "https://hacker-news.firebaseio.com/v0/topstories.json",
        timeout=10,
    )
    print(f"HackerNews: {len(r.json())} stories OK")
except Exception as e:
    print(f"HackerNews: FAILED {e}")
