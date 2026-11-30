"""
Manga update tracker -> Discord webhook.

Data source: MangaDex public API (no auth needed for read endpoints).
State: none needed. We simply check whether the latest chapter was
published within the last ~26 hours, so a daily cron never misses one.

Setup:
  1. Fill TRACKED below with manga UUIDs (find them via
     https://api.mangadex.org/manga?title=Your%20Title -- the "id" field).
  2. Set the DISCORD_WEBHOOK_URL environment variable.
  3. Run daily (see .github/workflows/manga-check.yml).
"""

import json
import os
import time
import urllib.parse
import urllib.request

# ---- config -----------------------------------------------------------------
# manga UUID -> title to show in Discord
TRACKED = {
    # "a1c7c817-4e59-43b7-9365-09675a149a6f": "one-piece",
    # "a96676e5-8ae2-425e-b549-7f15dd07a4cb": "One Piece",
}

LANGUAGE = "en"
WINDOW_SECONDS = 26 * 3600  # a bit over 24h so a delayed run can't skip a chapter

DISCORD_WEBHOOK = os.environ["DISCORD_WEBHOOK_URL"]
USER_AGENT = "manga-tracker/1.0 (personal discord notifier)"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def latest_chapter(manga_id):
    qs = urllib.parse.urlencode({
        "translatedLanguage[]": LANGUAGE,
        "order[chapter]": "desc",
        "limit": 1,
        "includes[]": "scanlation_group",
    })
    data = get(f"https://api.mangadex.org/manga/{manga_id}/feed?{qs}")
    if not data["data"]:
        return None
    ch = data["data"][0]
    a = ch["attributes"]
    group = next(
        (rel["attributes"]["name"] for rel in ch.get("relationships", [])
         if rel["type"] == "scanlation_group"),
        "",
    )
    return {
        "id": ch["id"],
        "num": a.get("chapter") or "?",
        "title": a.get("title") or "",
        "published": a["publishAt"],
        "external": a.get("externalUrl"),   # e.g. official simulpub on MangaPlus
        "group": group,
    }


def post_discord(manga_title, ch):
    if ch["external"]:
        url = ch["external"]
    else:
        # Cubari proxies the MangaDex chapter in its own reader:
        url = f"https://cubari.moe/read/mangadex/{ch['id']}"
    desc = f"Chapter {ch['num']}"
    if ch["title"]:
        desc += f" - {ch['title']}"
    if ch["group"]:
        desc += f"  |  by {ch['group']}"

    payload = {
        "username": "Manga Tracker",
        "embeds": [{
            "title": f"{manga_title} - new chapter!",
            "description": desc,
            "url": url,
            "color": 0x2E86AB,
            "footer": {"text": f"Published {ch['published'][:10]}"},
        }],
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        DISCORD_WEBHOOK, data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        print(f"posted {manga_title} ch.{ch['num']} -> {r.status}")


def main():
    now = time.time()
    for manga_id, title in TRACKED.items():
        try:
            ch = latest_chapter(manga_id)
        except Exception as e:
            print(f"{title}: API error {e}")
            continue
        if not ch:
            print(f"{title}: no {LANGUAGE} chapters found")
            continue
        age = now - time.mktime(time.strptime(ch["published"][:19], "%Y-%m-%dT%H:%M:%S"))
        if age <= WINDOW_SECONDS:
            post_discord(title, ch)
        else:
            print(f"{title}: latest ch.{ch['num']} is {age/3600:.1f}h old, no post")


if __name__ == "__main__":
    main()
