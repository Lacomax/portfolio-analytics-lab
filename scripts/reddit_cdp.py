"""Reddit scraper via Chrome DevTools Protocol (CDP).

Requires Chrome running with --remote-debugging-port=9222
Usage: from scripts.reddit_cdp import RedditCDP
"""

from __future__ import annotations

import asyncio
import json
import urllib.request
from dataclasses import dataclass

CDP_URL = "http://127.0.0.1:9222"


@dataclass
class RedditPost:
    title: str = ""
    url: str = ""
    score: str = ""
    subreddit: str = ""
    author: str = ""
    date: str = ""
    comments_count: str = ""
    selftext: str = ""


class RedditCDP:
    """Control Reddit via Chrome DevTools Protocol."""

    def __init__(self) -> None:
        self.browser_ws: str = ""
        self._ws = None

    def _get_browser_ws(self) -> str:
        resp = urllib.request.urlopen(f"{CDP_URL}/json/version")
        data = json.loads(resp.read())
        return data["webSocketDebuggerUrl"]

    def _get_tabs(self) -> list[dict]:
        resp = urllib.request.urlopen(f"{CDP_URL}/json")
        return json.loads(resp.read())

    def _find_reddit_tab(self) -> dict | None:
        for t in self._get_tabs():
            if "reddit" in t.get("url", "") and t["type"] == "page":
                return t
        return None

    async def navigate_and_extract(
        self, url: str, extract_js: str, wait_secs: float = 4.0
    ) -> str:
        """Navigate to URL in existing Reddit tab and extract content."""
        import websockets

        tab = self._find_reddit_tab()
        if not tab:
            # Create new tab via browser WS
            browser_ws = self._get_browser_ws()
            async with websockets.connect(browser_ws, max_size=10 * 1024 * 1024) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "id": 1,
                            "method": "Target.createTarget",
                            "params": {"url": url},
                        }
                    )
                )
                resp = json.loads(await ws.recv())
                _ = resp["result"]["targetId"]  # noqa: F841
                await asyncio.sleep(wait_secs)
            # Re-find tab
            tab = self._find_reddit_tab()
            if not tab:
                return "ERROR: Could not create Reddit tab"

        ws_url = tab["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
            # Navigate
            await ws.send(
                json.dumps(
                    {
                        "id": 1,
                        "method": "Page.navigate",
                        "params": {"url": url},
                    }
                )
            )
            # Drain messages until nav response
            for _ in range(20):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
                if msg.get("id") == 1:
                    break

            # Wait for page load
            await asyncio.sleep(wait_secs)

            # Extract content
            await ws.send(
                json.dumps(
                    {
                        "id": 2,
                        "method": "Runtime.evaluate",
                        "params": {"expression": extract_js},
                    }
                )
            )

            for _ in range(20):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if msg.get("id") == 2:
                    return msg.get("result", {}).get("result", {}).get("value", "")

        return ""

    async def search_subreddit(
        self,
        subreddit: str,
        query: str,
        sort: str = "relevance",
        time_filter: str = "year",
    ) -> str:
        """Search within a subreddit and return post titles + URLs."""
        url = f"https://old.reddit.com/r/{subreddit}/search?q={query.replace(' ', '+')}&restrict_sr=on&sort={sort}&t={time_filter}"

        js = """
        (function() {
            var results = [];
            var posts = document.querySelectorAll('.search-result');
            if (posts.length === 0) {
                // Try alternative selectors for old.reddit search
                posts = document.querySelectorAll('.thing');
            }
            posts.forEach(function(p, i) {
                if (i >= 25) return;
                var link = p.querySelector('a.search-link') || p.querySelector('a.title') || p.querySelector('a[data-click-id="body"]');
                var score = p.querySelector('.search-score') || p.querySelector('.score.unvoted');
                var time = p.querySelector('time') || p.querySelector('.search-time');
                var sub = p.querySelector('.search-subreddit-link') || p.querySelector('.subreddit');
                if (link) {
                    results.push({
                        title: link.textContent.trim().substring(0, 200),
                        url: link.href,
                        score: score ? score.textContent.trim() : '',
                        date: time ? time.textContent.trim() : '',
                        subreddit: sub ? sub.textContent.trim() : ''
                    });
                }
            });
            return JSON.stringify(results);
        })()
        """
        raw = await self.navigate_and_extract(url, js, wait_secs=4)
        return raw

    async def get_subreddit_top(
        self, subreddit: str, time_filter: str = "month", limit: int = 25
    ) -> str:
        """Get top posts from a subreddit."""
        url = f"https://old.reddit.com/r/{subreddit}/top/?sort=top&t={time_filter}"

        js = f"""
        (function() {{
            var results = [];
            var posts = document.querySelectorAll('.thing.link');
            posts.forEach(function(p, i) {{
                if (i >= {limit}) return;
                var link = p.querySelector('a.title');
                var score = p.querySelector('.score.unvoted') || p.querySelector('.score.likes');
                var time_el = p.querySelector('time');
                var comments = p.querySelector('.comments');
                var author = p.querySelector('.author');
                if (link) {{
                    results.push({{
                        title: link.textContent.trim().substring(0, 200),
                        url: link.href,
                        score: score ? score.textContent.trim() : '0',
                        date: time_el ? time_el.getAttribute('datetime') || time_el.textContent.trim() : '',
                        author: author ? author.textContent.trim() : '',
                        comments: comments ? comments.textContent.trim() : ''
                    }});
                }}
            }});
            return JSON.stringify(results);
        }})()
        """
        raw = await self.navigate_and_extract(url, js, wait_secs=4)
        return raw

    async def get_post_content(self, post_url: str) -> str:
        """Navigate to a specific post and extract title + selftext + top comments."""
        # Ensure old.reddit
        if "old.reddit.com" not in post_url:
            post_url = post_url.replace("www.reddit.com", "old.reddit.com").replace(
                "reddit.com", "old.reddit.com"
            )

        js = """
        (function() {
            var title = document.querySelector('a.title');
            var selftext = document.querySelector('.usertext-body .md');
            var comments = [];
            document.querySelectorAll('.comment .entry').forEach(function(c, i) {
                if (i >= 15) return;
                var author = c.querySelector('.author');
                var score = c.querySelector('.score.unvoted') || c.querySelector('.score');
                var body = c.querySelector('.usertext-body .md');
                if (body) {
                    comments.push({
                        author: author ? author.textContent.trim() : '',
                        score: score ? score.textContent.trim() : '',
                        text: body.textContent.trim().substring(0, 500)
                    });
                }
            });
            return JSON.stringify({
                title: title ? title.textContent.trim() : '',
                selftext: selftext ? selftext.textContent.trim().substring(0, 3000) : '',
                url: window.location.href,
                comments: comments
            });
        })()
        """
        raw = await self.navigate_and_extract(post_url, js, wait_secs=5)
        return raw


async def test():
    """Quick test."""
    cdp = RedditCDP()
    print("Getting top posts from r/algotrading...")
    result = await cdp.get_subreddit_top("algotrading", time_filter="month", limit=10)
    try:
        posts = json.loads(result)
        for p in posts:
            print(f"  [{p.get('score','')}] {p.get('title','')[:80]}")
    except json.JSONDecodeError:
        print(f"Raw: {result[:500]}")


if __name__ == "__main__":
    asyncio.run(test())
