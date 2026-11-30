import json
import os
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from curl_cffi import requests

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK"]
DATA_FILE = "manga_data.json"

with open(DATA_FILE, "r", encoding="utf-8") as f:
    data = json.load(f)

updated = False

with requests.Session(impersonate="chrome") as session:
    for name, info in data.items():
        try:
            resp = session.get(info["url"], timeout=20)
            if resp.status_code != 200:
                print(f"[{name}] HTTP {resp.status_code}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            el = soup.select_one(info["selector"])
            if not el:
                print(f"[{name}] Selector not found")
                continue

            title = el.get_text(strip=True)
            link = urljoin(info["url"], el.get("href", info["url"]))

            if title != info.get("last_chapter"):
                data[name]["last_chapter"] = title
                updated = True

                # Send Discord Webhook notification
                payload = {
                    "embeds": [{
                        "title": f"📖 New Chapter: {name}",
                        "description": f"**{title}** is now available!",
                        "url": link,
                        "color": 5763719
                    }]
                }
                requests.post(WEBHOOK_URL, json=payload, timeout=10)
                print(f"[{name}] Updated to {title}")
        except Exception as e:
            print(f"[{name}] Error: {e}")

if updated:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
