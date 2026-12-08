# Why It Spread — automatic Substack publishing

Publishes the daily **Why It Spread** post to
[whyitspread.substack.com](https://whyitspread.substack.com) from this
repo's tracker data, on GitHub Actions. **No Muse plan tokens are used**:
writing is one single-shot Google Gemini API call on the **free tier**
(see Cost). The generated editions say so in their Disclosure line.

## Flow

```
daily workflow (12:00 UTC) ──► digests/YYYY-MM-DD.json
        │ workflow_run
        ▼
publish-substack.yml (weekdays, ~noon PT)
        ├─ make_post.py   ──► selects specimen, builds compact payload
        ├─ generate.py    ──► ONE Gemini call ──► substack/posts/YYYY-MM-DD.md
        │                     (no key / API error -> template fallback)
        ├─ publish.py     ──► Substack draft API ──► published post (free, everyone)
        └─ commit back    ──► posts/ + published.json
```

- `make_post.py` — picks the day's specimen from the latest digest
  (≥3-platform clusters first, then highest virality score; V ≥ 60
  qualifies, mirroring the publication's basic pick rules) and builds the
  **compact payload** for generation: the specimen's stats/links/cluster
  plus one-line runner-ups — never the whole digest. It also contains the
  template generator used as fallback.
- `generate.py` — one Gemini call per post. The fixed style/format spec
  is the system instruction; the user content is only the compact
  payload. `maxOutputTokens` 4000, thinking budget 0, temperature 0.7.
  Token usage (from `usageMetadata`) is printed to the workflow log and
  saved in a `YYYY-MM-DD.meta.json` sidecar, which `publish.py` merges
  into the post's `published.json` entry (`tokens_in`, `tokens_out`,
  `model`).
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

## Cost

Generation runs on the **Gemini API free tier: $0**. One post uses
roughly ~1–2k input tokens (fixed system spec + compact specimen
payload) and ~2–2.5k output tokens — far inside the free tier's daily
limits for `gemini-2.5-flash`, and the workflow makes exactly one call
per weekday post. Compare: drafting these posts interactively burned
the owner's Muse plan allowance (the Dec 5 token-burn problem that
motivated this pipeline). The model is swappable via the `MODEL` env
var in `generate.py` (default `gemini-2.5-flash`).

Free-tier caveats: prompts on the free tier **may be used by Google to
improve its products** (the inputs here are public trend data, nothing
private), and free-tier rate limits apply — plenty for 1 post/day. If
the key's project ever switches to a paid tier, the same usage would
cost on the order of a cent per post.

## Setup — two repo secrets (owner)

**1. `GEMINI_API_KEY`** (writing; without it, posts fall back to the
plain template generator):

1. Go to <https://aistudio.google.com> → **Get API key** → create a
   standard API key in your Gemini project.
2. GitHub: repo **Settings → Secrets and variables → Actions → New
   repository secret**, name `GEMINI_API_KEY`, paste the key.

**2. `SUBSTACK_COOKIE`** (publishing):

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
python3 substack/make_post.py                      # template post (fallback path)
GEMINI_API_KEY='…' python3 substack/generate.py    # Gemini-written post
python3 substack/publish.py substack/posts/2026-12-07.md --dry-run
SUBSTACK_COOKIE='…' python3 substack/publish.py substack/posts/2026-12-07.md
python3 -m unittest discover -s substack/tests -v  # offline tests (API mocked)
```

Note: the cookie must never be committed — `published.json` and `posts/`
are safe to commit; the cookie lives only in the GitHub secret / your
local environment.

## Publishing route (updated 2026-12-07)

Publishing now runs from the owner's Mac — see `substack/mac/README.md`.
Substack is behind Cloudflare, which blocks the publish API from GitHub
datacenter IPs (HTTP 403 "Just a moment..."), so the
`Publish Why It Spread to Substack` Actions workflow is disabled. The
tracker Action still commits `digests/*.json` daily; the Mac runner
pulls, generates (Gemini), publishes, and commits the ledger back.
