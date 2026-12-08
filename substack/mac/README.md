# Why It Spread — Mac publisher

Publishes the daily Why It Spread post to whyitspread.substack.com from
this Mac instead of GitHub Actions. Substack sits behind Cloudflare,
which blocks the publish API from GitHub datacenter IPs (HTTP 403
"Just a moment...", verified twice on 2026-12-07); from a home IP the
same `substack/publish.py` works. The GitHub workflow
`Publish Why It Spread to Substack` is therefore **disabled** — the
daily tracker Action still runs and commits `digests/*.json`, which is
all this runner needs.

Pipeline per run (`run_daily.sh`): `git pull` → `substack/generate.py`
(one Gemini free-tier call; template fallback) → `substack/publish.py`
(cookie auth, dedupe via `substack/published.json`) → commit post +
ledger back and push.

## One-time install (Mac)

1. Clone (or pull) this repo at the path the plist expects:
   `~/projects/virality-tracker`. If you keep it elsewhere, edit the
   path in the plist below before loading it.
2. Create the secrets file (never commit it):
   ```
   nano ~/.whyitspread.env
   ```
   with exactly:
   ```
   GEMINI_API_KEY=<key from aistudio.google.com>
   SUBSTACK_COOKIE=<full Cookie header value from a signed-in Substack tab; must contain substack.sid=>
   ```
   then `chmod 600 ~/.whyitspread.env`. The cookie expires about
   90 days out (the one set up on 2026-12-07 expires 2027-03-08);
   refresh by re-copying the `cookie:` request header from DevTools →
   Network on whyitspread.substack.com.
3. Install the schedule (weekdays 12:00 local):
   ```
   cp substack/mac/com.sanzgiri.whyitspread.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.sanzgiri.whyitspread.plist
   ```
4. Optional but recommended — the 09:00 generate-only job (see
   "Preview before publication" below):
   ```
   cp substack/mac/com.sanzgiri.whyitspread-generate.plist ~/Library/LaunchAgents/
   launchctl load ~/Library/LaunchAgents/com.sanzgiri.whyitspread-generate.plist
   ```

## Preview before publication

With the generate-only job installed, the day runs in two phases:

- **09:00** — `run_daily.sh --generate-only` pulls, generates the day's
  post, and commits `substack/posts/<date>.md` to this repo. Nothing is
  published.
- **09:00–12:00** — read the post at
  `github.com/sanzgiri/virality-tracker/blob/main/substack/posts/<date>.md`
  (or in the local clone). Edit it in the GitHub web UI if you like —
  human edits are published as-is. **Delete the file to veto that day's
  post entirely.**
- **12:00** — the normal job pulls (picking up any edits), skips
  generation because the file exists, and publishes its contents.

No review is required: if you never look, the noon run publishes the
generated post exactly as before.

## Test manually

```
bash substack/mac/run_daily.sh
tail -f ~/.whyitspread.log
```

A successful run logs a `PUBLISHED:` line with the post URL. Re-running
is safe: `published.json` dedupe skips anything already posted.

## Logs

- Runner log: `~/.whyitspread.log`
- launchd stdout/stderr: `~/Library/Logs/whyitspread.out.log`,
  `~/Library/Logs/whyitspread.err.log`

## Reverting to GitHub Actions publishing

`gh workflow enable "Publish Why It Spread to Substack" --repo sanzgiri/virality-tracker`
— but expect the Cloudflare 403s to return; that is why this exists.
