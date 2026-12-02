"""
Checks every page listed in manga.json and posts new chapters to a Discord webhook.
Meant to run on a schedule in GitHub Actions; "already seen" state lives in state.json.

Detection order per page: RSS/Atom feed -> chapter-looking links -> page text hash.
The first time a manga is seen it only records a baseline (no spam about old chapters).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
MANGA_FILE = Path(os.getenv("MANGA_FILE", ROOT / "manga.json"))
STATE_FILE = Path(os.getenv("STATE_FILE", ROOT / "state.json"))
WEBHOOK = os.getenv("DISCORD_WEBHOOK_URL")
MAX_PER_MANGA = 5

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("manga-check")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}
CHAPTER_RE = re.compile(
    r"(chapter|chap|ch|episode|ep|capitulo|chapitre|scan)[-_/ .]?\d+|/c\d+|/\d+(\.\d+)?/?$",
    re.IGNORECASE,
)


async def fetch(session: aiohttp.ClientSession, url: str) -> str:
    async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=25)) as r:
        r.raise_for_status()
        return await r.text(errors="ignore")


def parse_feed(xml: str, base_url: str) -> dict[str, str]:
    soup = BeautifulSoup(xml, "xml")
    out: dict[str, str] = {}
    for item in soup.find_all(["item", "entry"]):
        title = item.find("title")
        link_tag = item.find("link")
        guid = item.find(["guid", "id"])
        link = None
        if link_tag is not None:
            link = link_tag.get("href") or link_tag.get_text(strip=True)
        key = (guid.get_text(strip=True) if guid else None) or link
        if key:
            text = (title.get_text(strip=True) if title else key)[:200]
            out[key] = f"{text}\n{urljoin(base_url, link)}" if link else text
    return out


def find_feed_url(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("link", attrs={"type": re.compile(r"application/(rss|atom)\+xml", re.I)})
    if tag and tag.get("href"):
        return urljoin(base_url, tag["href"])
    return None


def parse_chapter_links(html: str, base_url: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    host = urlparse(base_url).netloc
    out: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, a["href"]).split("#")[0]
        p = urlparse(href)
        if p.netloc != host or href.rstrip("/") == base_url.rstrip("/"):
            continue
        if CHAPTER_RE.search(p.path):
            text = " ".join(a.get_text(" ", strip=True).split())[:150] or p.path
            out[href] = f"{text}\n{href}"
    return out


def page_hash(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    return {f"hash:{hashlib.sha256(text.encode()).hexdigest()}": "The page content changed"}


async def scan(session: aiohttp.ClientSession, url: str) -> dict[str, str]:
    html = await fetch(session, url)
    if html.lstrip().startswith("<?xml") or "<rss" in html[:500] or "<feed" in html[:500]:
        items = parse_feed(html, url)
        if items:
            return items
    feed = find_feed_url(html, url)
    if feed:
        try:
            items = parse_feed(await fetch(session, feed), feed)
            if items:
                return items
        except Exception as e:
            log.info("feed failed for %s: %s", url, e)
    return parse_chapter_links(html, url) or page_hash(html)


async def notify(session: aiohttp.ClientSession, name: str, url: str, text: str) -> None:
    if not WEBHOOK:
        log.warning("DISCORD_WEBHOOK_URL not set; would have posted: %s / %s", name, text)
        return
    payload = {
        "embeds": [
            {"title": f"New update: {name}", "description": text, "url": url, "color": 0x2ECC71}
        ]
    }
    for _ in range(3):
        async with session.post(WEBHOOK, json=payload) as r:
            if r.status == 429:
                wait = float((await r.json()).get("retry_after", 2))
                await asyncio.sleep(wait)
                continue
            if r.status >= 400:
                log.warning("webhook error %s: %s", r.status, await r.text())
            return


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


async def main() -> int:
    manga = load_json(MANGA_FILE, [])
    state: dict[str, list[str]] = load_json(STATE_FILE, {})
    urls = {m["url"] for m in manga}
    state = {u: k for u, k in state.items() if u in urls}  # forget removed manga

    sem = asyncio.Semaphore(5)
    async with aiohttp.ClientSession() as session:

        async def one(m: dict) -> None:
            url, name = m["url"], m.get("name") or urlparse(m["url"]).netloc
            async with sem:
                try:
                    items = await scan(session, url)
                except Exception as e:
                    log.warning("check failed for %s: %s", url, e)
                    return  # keep old state so we retry next run
            seen = set(state.get(url, []))
            first_run = url not in state
            new = {k: v for k, v in items.items() if k not in seen}
            state[url] = sorted(seen | set(items))
            if first_run:
                log.info("baseline for %s: %d entries", name, len(items))
                return
            for text in list(new.values())[:MAX_PER_MANGA]:
                log.info("new for %s: %s", name, text.splitlines()[0])
                await notify(session, name, url, text)

        await asyncio.gather(*(one(m) for m in manga))

    STATE_FILE.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
