# Why It Spread — automatic Substack publishing

Publishes the daily **Why It Spread** post to
[whyitspread.substack.com](https://whyitspread.substack.com) from this
repo's tracker data, on GitHub Actions, with **no Muse / LLM involvement
at any step**. The generated editions say so in their Disclosure line.

## Flow

```
daily workflow (12:00 UTC) ──► digests/YYYY-MM-DD.json
        │ workflow_run
        ▼
publish-substack.yml (weekdays, ~noon PT)
        ├─ make_post.py   ──► substack/posts/YYYY-MM-DD.md   (if missing)
        ├─ publish.py     ──► Substack draft API ──► published post (free, everyone)
        └─ commit back    ──► posts/ + published.json
```

- `make_post.py` — picks the day's specimen from the latest digest
  (≥3-platform clusters first, then highest virality score; V ≥ 60
  qualifies, mirroring the publication's basic pick rules) and fills the
  publication's format — *The Specimen / Where Did This Come From? /
  Why Now? / What It Says About Us / The Check*, plus Sources and
  Disclosure lines — with the item's real stats and links. Template text
  only; it invents no narrative.
- `publish.py` — converts the post's markdown to Substack's draft
  document format, creates a draft via the unofficial API
  (`POST /api/v1/drafts`), publishes it (`POST /api/v1/drafts/<id>/publish`),
  and records it in `published.json`. Supports `--dry-run` (prints the
  payload, no network).
- **Human override:** if you place your own file at
  `substack/posts/YYYY-MM-DD.md` before the run, `make_post.py` leaves it
  untouched and `publish.py` publishes it exactly as written.

## Dedupe

`published.json` records every published post (slug, title, URL, date).
`publish.py` skips any post whose title slug is already recorded, so
re-runs, overlapping triggers (workflow_run + cron + manual), and retries
never double-post. It is seeded with the four posts published by hand in
Dec 2026.

## The one manual setup step (owner)

Publishing needs your Substack session cookie, once, as a repo secret:

1. In your browser, open <https://whyitspread.substack.com> while signed in.
2. Open DevTools → **Application** (Chrome) / **Storage** (Firefox) →
   **Cookies** → `https://substack.com`, and copy the full cookie string
   for the site — easiest: DevTools → **Network**, click any request to
   `substack.com`, and copy the whole `Cookie:` request header value.
   It must include `substack.sid`. **Treat it like a password** — it is
   your logged-in session.
3. GitHub: repo **Settings → Secrets and variables → Actions → New
   repository secret**, name `SUBSTACK_COOKIE`, paste the cookie value.

Until the secret exists, the workflow still runs and commits the
generated post, but the publish step skips with a clear log line.
Session cookies expire eventually (weeks–months); when publishing starts
failing with HTTP 401/403 in the workflow log, repeat steps 1–3.

## Local use

```bash
python3 substack/make_post.py                      # today's post
python3 substack/publish.py substack/posts/2026-12-07.md --dry-run
SUBSTACK_COOKIE='…' python3 substack/publish.py substack/posts/2026-12-07.md
python3 -m unittest discover -s substack/tests -v  # offline tests
```

Note: the cookie must never be committed — `published.json` and `posts/`
are safe to commit; the cookie lives only in the GitHub secret / your
local environment.
