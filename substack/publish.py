#!/usr/bin/env python3
"""Publish a prepared Why It Spread post to Substack.

Uses Substack's unofficial API, authenticated ONLY by the SUBSTACK_COOKIE
environment variable (a full Cookie header value from the owner's logged-in
browser session). The cookie is never printed, logged, or written to disk.

Usage:
    python3 publish.py posts/2026-12-07.md            # publish (needs env)
    python3 publish.py posts/2026-12-07.md --dry-run  # print payload, no network

Dedupe: published posts are recorded in published.json (next to this file)
keyed by slug; a post whose slug is already recorded is skipped, so re-runs
never double-post.

Stdlib only.
"""

import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLICATION = "whyitspread"
BASE = f"https://{PUBLICATION}.substack.com"
REGISTRY = HERE / "published.json"


# ---------------------------------------------------------------- markdown

def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:80].rstrip("-")


def parse_markdown(md: str):
    """Return (title, body_markdown). Title is the first '# ' heading."""
    lines = md.splitlines()
    title = ""
    body = []
    for line in lines:
        if not title and line.startswith("# "):
            title = line[2:].strip()
            continue
        body.append(line)
    return title, "\n".join(body).strip()


# ------------------------------------------------------- markdown -> doc JSON
# Substack's draft_body is a ProseMirror/Tiptap JSON document, sent as a
# JSON *string*. This converter covers the constructs our posts use:
# ## headings, paragraphs, **bold**, *italic*, [links](url), - lists, > quotes.

INLINE_RE = re.compile(
    r"(\*\*.+?\*\*|\*[^*]+?\*|\[[^\]]+\]\([^)]+\)|`[^`]+`)"
)


def _inline(text: str):
    nodes = []
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            nodes.append({"type": "text", "text": part[2:-2],
                          "marks": [{"type": "bold"}]})
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            nodes.append({"type": "text", "text": part[1:-1],
                          "marks": [{"type": "italic"}]})
        elif part.startswith("[") and "](" in part:
            label = part[1:part.index("](")]
            url = part[part.index("](") + 2:-1]
            nodes.append({"type": "text", "text": label,
                          "marks": [{"type": "link", "attrs": {"href": url}}]})
        elif part.startswith("`") and part.endswith("`"):
            nodes.append({"type": "text", "text": part[1:-1],
                          "marks": [{"type": "code"}]})
        else:
            nodes.append({"type": "text", "text": part})
    return nodes or [{"type": "text", "text": text}]


def markdown_to_doc(body_md: str) -> dict:
    content = []
    para = []
    list_items = []

    def flush_para():
        if para:
            content.append({"type": "paragraph",
                            "content": _inline(" ".join(para))})
            para.clear()

    def flush_list():
        if list_items:
            content.append({
                "type": "bullet_list",
                "content": [
                    {"type": "list_item",
                     "content": [{"type": "paragraph",
                                  "content": _inline(item)}]}
                    for item in list_items
                ],
            })
            list_items.clear()

    for raw in body_md.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            flush_para(); flush_list()
            content.append({"type": "heading", "attrs": {"level": 2},
                            "content": _inline(line[3:].strip())})
        elif line.startswith("### "):
            flush_para(); flush_list()
            content.append({"type": "heading", "attrs": {"level": 3},
                            "content": _inline(line[4:].strip())})
        elif line in ("---", "***"):
            flush_para(); flush_list()
            content.append({"type": "horizontal_rule"})
        elif line.startswith("- ") or line.startswith("* "):
            flush_para()
            list_items.append(line[2:].strip())
        elif line.startswith("> "):
            flush_para(); flush_list()
            content.append({"type": "blockquote",
                            "content": [{"type": "paragraph",
                                         "content": _inline(line[2:].strip())}]})
        elif not line:
            flush_para(); flush_list()
        else:
            flush_list()
            para.append(line)
    flush_para(); flush_list()
    if not content:
        content = [{"type": "paragraph", "content": _inline(body_md)}]
    return {"type": "doc", "content": content}


def build_payload(title: str, body_md: str, author_id=None) -> dict:
    doc = markdown_to_doc(body_md)
    payload = {
        "draft_title": title,
        "draft_subtitle": "",
        "draft_body": json.dumps(doc),
        "audience": "everyone",
        "type": "newsletter",
        "should_send_free_preview": False,
    }
    if author_id:
        payload["draft_bylines"] = [{"id": author_id, "is_guest": False}]
    return payload


# ---------------------------------------------------------------- registry

def load_registry() -> dict:
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text())
    return {"posts": []}


def already_published(reg: dict, slug: str) -> bool:
    return any(p.get("slug") == slug for p in reg.get("posts", []))


def record(reg: dict, slug: str, url: str, title: str, meta: dict = None):
    entry = {"slug": slug, "title": title, "url": url,
             "published_date": date.today().isoformat()}
    if meta:
        for key in ("generator", "model", "tokens_in", "tokens_out"):
            if meta.get(key) is not None:
                entry[key] = meta[key]
    reg.setdefault("posts", []).append(entry)
    REGISTRY.write_text(json.dumps(reg, indent=2) + "\n")


def load_meta_for(post_path: Path):
    """Generation sidecar written by generate.py (usage/model), if present."""
    # posts are named YYYY-MM-DD.md -> sidecar YYYY-MM-DD.meta.json
    sidecar = post_path.parent / (post_path.stem + ".meta.json")
    if sidecar.exists():
        try:
            return json.loads(sidecar.read_text())
        except json.JSONDecodeError:
            return None
    return None


# -------------------------------------------------------------------- http

def _request(method: str, url: str, cookie: str, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Cookie", cookie)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "why-it-spread-publisher/1.0")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Substack API {method} {url} -> HTTP {e.code}: {detail}")


def fetch_author_id(cookie: str):
    """Best-effort: the logged-in user's id, for draft_bylines."""
    try:
        me = _request("GET", "https://substack.com/api/v1/user/profile/self", cookie)
        return me.get("id")
    except Exception:
        return None


def publish(title: str, body_md: str, cookie: str) -> str:
    author_id = fetch_author_id(cookie)
    payload = build_payload(title, body_md, author_id)
    draft = _request("POST", f"{BASE}/api/v1/drafts", cookie, payload)
    draft_id = draft.get("id")
    if not draft_id:
        raise RuntimeError(f"Draft creation returned no id: {str(draft)[:300]}")
    result = _request("POST", f"{BASE}/api/v1/drafts/{draft_id}/publish",
                      cookie, {})
    url = (result.get("canonical_url")
           or (f"{BASE}/p/{result['slug']}" if result.get("slug") else None)
           or f"{BASE}/p/{slugify(title)}")
    return url


# --------------------------------------------------------------------- cli

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", help="Post markdown file to publish")
    ap.add_argument("--dry-run", action="store_true",
                    help="Build and print the payload; no network, no cookie needed")
    args = ap.parse_args(argv)

    path = Path(args.file)
    if not path.exists():
        print(f"ERROR: post file not found: {path}", file=sys.stderr)
        return 2
    title, body_md = parse_markdown(path.read_text())
    if not title:
        print("ERROR: no '# ' title heading found in post file", file=sys.stderr)
        return 2
    slug = slugify(title)

    reg = load_registry()
    if already_published(reg, slug):
        print(f"SKIP: '{title}' (slug {slug}) is already in published.json")
        return 0

    if args.dry_run:
        payload = build_payload(title, body_md)
        print(json.dumps({"title": title, "slug": slug,
                          "payload": payload}, indent=2))
        return 0

    cookie = os.environ.get("SUBSTACK_COOKIE", "").strip()
    if not cookie:
        print("SKIP: SUBSTACK_COOKIE is not set — not publishing. "
              "Add it as a repo secret (see substack/README.md).")
        return 0

    url = publish(title, body_md, cookie)
    record(reg, slug, url, title, meta=load_meta_for(path))
    print(f"PUBLISHED: {title}\n{url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
