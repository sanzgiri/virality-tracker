#!/usr/bin/env python3
"""Generate today's Why It Spread post with ONE Gemini API call.

Provider: Google Gemini (AI Studio free tier by default), model from the
MODEL env var (default gemini-3.5-flash-lite), key from GEMINI_API_KEY.
Single-shot: one request, no tools, no agent loop, no retries. The fixed
style/format spec is the system instruction; the user content is ONLY the
compact specimen payload built by make_post.build_payload (specimen +
one-line runner-ups) — never the whole digest.

Fallbacks (each logged): no GEMINI_API_KEY, an API error, or output that
fails the section check -> the template generator (make_post.build_post),
so the pipeline still produces a post.

Writes substack/posts/YYYY-MM-DD.md (skips if it exists — human-edited
files win) plus a sidecar YYYY-MM-DD.meta.json with {generator, model,
tokens_in, tokens_out}; publish.py merges the usage into published.json.

Usage: python3 generate.py [--date YYYY-MM-DD] [--digest PATH]
Stdlib only.
"""

import argparse
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_post  # noqa: E402

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_OUTPUT_TOKENS = 8000
REQUIRED_SECTIONS = [
    "## The Specimen", "## Where Did This Come From?", "## Why Now?",
    "## What It Says About Us", "## The Check", "Sources:", "Disclosure:",
]

SYSTEM_PROMPT = """You write "Why It Spread", a daily Substack by Ashutosh Sanzgiri for curious general readers — warm, curious, plain-spoken, in the spirit of Freakonomics and Everybody Lies. One expressive trend per day from a US cross-platform virality tracker: what spread, its backstory, and what it tells us about ourselves.

Output ONLY the post markdown, nothing else:
- First line: a "# " headline — editorial, specific, not clickbait, not the raw trend title.
- Then these sections in order, each a "## " heading: The Specimen / Where Did This Come From? / Why Now? / What It Says About Us / The Check
- Total length 1,100-1,400 words.
- The Specimen: what the item is, with its real stats and link from the input.
- Where Did This Come From?: the backstory — ONLY facts present in the input data. If the input has little backstory, say what is known and stop; do not invent history, quotes, dates, or people.
- Why Now?: why it is spreading now, grounded in the input (timing, format, cluster across platforms).
- What It Says About Us: open with one bolded claim sentence, then support it. The claim is interpretation, clearly framed as such.
- The Check: one warm signal and one honest complication, drawn from the input's coverage/runner-ups where possible. End with a bolded "**Confidence: Suggestive.**" (or "Established" only if the input's evidence is overwhelming) plus one sentence on why.
- Then an italic Sources line: "*Sources: US Virality Tracker daily digest, <date> (<specimen> V<score> <tier>, #<rank> on <platform>); tracker data: https://sanzgiri.github.io/virality-tracker/*"
- Then an italic Disclosure line: "*Disclosure: this edition was drafted by AI (Google Gemini) from US Virality Tracker data and published automatically without human review. Figures are the tracker's snapshot for the day.*"

Claim discipline: use only facts in the input JSON. No invented statistics, quotes, or events. Friendly tone, no hype words, no emoji."""


def build_request(model: str, payload: dict) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{
            "role": "user",
            "parts": [{"text": json.dumps(payload, ensure_ascii=False)}],
        }],
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": MAX_OUTPUT_TOKENS,
            # No thinkingConfig: gemini-3.5-flash-lite rejects
            # thinkingBudget with HTTP 400 (verified 2026-12-08);
            # 2.5-flash accepted it. The lite model thinks internally
            # anyway and returns thought signatures, which the parser
            # ignores (it only joins part text).
        },
    }


def call_gemini(model: str, payload: dict, api_key: str):
    """One single-shot request. Returns (text, usage_dict)."""
    body = json.dumps(build_request(model, payload)).encode()
    req = urllib.request.Request(
        f"{API_ROOT}/{model}:generateContent", data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-goog-api-key", api_key)
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode())
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts).strip()
    usage_meta = data.get("usageMetadata", {})
    usage = {
        "tokens_in": usage_meta.get("promptTokenCount"),
        "tokens_out": usage_meta.get("candidatesTokenCount"),
        "model": model,
    }
    return text, usage


def valid_post(text: str) -> bool:
    return text.startswith("# ") and all(s in text for s in REQUIRED_SECTIONS)


def write_outputs(post_date: str, text: str, meta: dict) -> Path:
    make_post.POSTS.mkdir(parents=True, exist_ok=True)
    out = make_post.POSTS / f"{post_date}.md"
    out.write_text(text.rstrip() + "\n")
    (make_post.POSTS / f"{post_date}.meta.json").write_text(
        json.dumps(meta, indent=2) + "\n")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=None)
    ap.add_argument("--digest", default=None)
    args = ap.parse_args(argv)

    post_date = args.date or make_post.today_pt()
    target = make_post.POSTS / f"{post_date}.md"
    if target.exists():
        print(f"SKIP: {target} already exists — leaving it untouched.")
        return 0

    if args.digest:
        digest = json.loads(Path(args.digest).read_text())
        digest_date = digest.get("date", post_date)
    else:
        digest = make_post.load_digest(post_date)
        digest_date = digest.get("date", post_date)

    model = os.environ.get("MODEL", DEFAULT_MODEL)
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    def template_fallback(reason: str) -> int:
        print(f"GENERATOR: template ({reason})")
        try:
            text = make_post.build_post(digest, digest_date)
        except ValueError as e:
            print(f"SKIP: {e}")
            return 0
        out = write_outputs(post_date, text,
                            {"generator": "template", "model": None,
                             "tokens_in": None, "tokens_out": None})
        print(f"WROTE: {out}")
        return 0

    if not api_key:
        return template_fallback("GEMINI_API_KEY not set")

    try:
        payload = make_post.build_payload(digest, digest_date)
    except ValueError as e:
        print(f"SKIP: {e}")
        return 0

    try:
        text, usage = call_gemini(model, payload, api_key)
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError,
            IndexError, json.JSONDecodeError) as e:
        return template_fallback(f"Gemini call failed: {e}")

    if not valid_post(text):
        return template_fallback("Gemini output failed the section check")

    print(f"GENERATOR: gemini model={usage['model']} "
          f"tokens_in={usage['tokens_in']} tokens_out={usage['tokens_out']}")
    meta = {"generator": "gemini", **usage}
    out = write_outputs(post_date, text, meta)
    print(f"WROTE: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
