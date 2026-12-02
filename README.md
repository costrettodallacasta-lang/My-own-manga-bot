# Manga update notifier (GitHub Actions + Discord webhook)

Free, no server. A GitHub Action runs every ~20 minutes, checks the pages listed in `manga.json`, and posts new chapters to your Discord channel.

## Setup (5 minutes)

1. **Create a Discord webhook**: channel settings > Integrations > Webhooks > New Webhook > Copy Webhook URL.
2. **Create a GitHub repo** (public = unlimited free minutes; private = 2,000 min/month, plenty for this) and push this folder to it.
3. In the repo: **Settings > Secrets and variables > Actions > New repository secret**
   name `DISCORD_WEBHOOK_URL`, value = the webhook URL.
4. In the repo: **Settings > Actions > General > Workflow permissions** > choose *Read and write permissions* (needed to save `state.json`).
5. Edit `manga.json` (see below) and commit. The workflow runs automatically; you can also press **Actions > Check manga updates > Run workflow**.

## Adding a manga

Open `manga.json` on github.com (pencil icon, works from your phone too) and add an entry:

```json
[
  { "name": "One Piece",   "url": "https://site-a.com/manga/one-piece" },
  { "name": "Some Manga",  "url": "https://site-b.com/series/some-manga/feed" }
]
```

Mind the commas between entries. If the site has an RSS feed, using the feed URL is the most reliable. The first run after adding only records existing chapters; you get messages for chapters released after that.

## How detection works

RSS/Atom feed on the page, then chapter-looking links, then (last resort) any change in the page text, which can be noisy. Check the Action's log to see which method was used ("baseline for X: N entries"; 1 entry means it fell back to page-change mode).

## Notes

- Scheduled runs can be delayed by GitHub, so expect checks every 20-30 minutes, not exactly 20.
- GitHub may pause scheduled workflows in a repo with no activity for a long time. If notifications stop, re-enable it under the Actions tab.
- Some sites block bots or load chapters with JavaScript, so no chapters are found. Use the site's RSS feed if it has one.
- Test locally: `pip install -r requirements.txt && DISCORD_WEBHOOK_URL=... python check.py`
