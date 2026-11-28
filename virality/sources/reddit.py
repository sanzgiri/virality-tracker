"""Reddit — RSS ended 2026-11-13 (Reddit shut down all .rss feeds; every URL
now returns HTTP 404 with an empty "Not Found" Atom doc). Primary source is
now the Arctic Shift archive (Pushshift successor, free, no key): posts from
the last 24h for r/memes and r/funny, ranked locally by archived score.
Caveats: r/popular is a curated feed, not a subreddit, so it is not archived
and has no replacement; archived scores/comment counts lag live Reddit, so
ranking is approximate — status is reported LIMITED, never OK. The legacy
RSS path remains as a fallback if Arctic Shift is down (or RSS ever returns).
Reddit publishes no US-only feed; these subreddits are global."""
from __future__ import annotations
import html, json, re, time, xml.etree.ElementTree as ET
from ..http import fetch
from ..models import Item

ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search"
ARCTIC_FEEDS = [("memes", True, 15), ("funny", True, 10)]  # (sub, is_meme, take)

def collect_arctic() -> tuple[list[Item], list[str]]:
    """Last-24h posts per subreddit from Arctic Shift, ranked by score."""
    import time as _t
    after = int(_t.time()) - 24 * 3600
    all_items, notes = [], []
    for sub, is_meme, take in ARCTIC_FEEDS:
        r = fetch(f"{ARCTIC}?subreddit={sub}&after={after}&limit=100&sort=desc")
        if not r.ok:
            notes.append(f"r/{sub} FAILED ({r.error})"); continue
        try:
            posts = json.loads(r.text).get("data", [])
        except ValueError:
            notes.append(f"r/{sub} FAILED (archive JSON parse)"); continue
        posts.sort(key=lambda p: (p.get("score") or 0, p.get("num_comments") or 0), reverse=True)
        got = []
        for p in posts[:take]:
            permalink = p.get("permalink") or ""
            url = "https://www.reddit.com" + permalink if permalink else (p.get("url") or "")
            if not p.get("title") or not url: continue
            img = ""
            u = p.get("url") or ""
            if "i.redd.it" in u: img = u
            else:
                try: img = p["preview"]["images"][0]["source"]["url"].replace("&amp;", "&")
                except Exception: img = ""
            got.append(Item(
                platform="reddit", title=p["title"].strip(), url=url,
                rank=len(got) + 1, list_size=take,
                author=f"r/{sub} /u/{p.get('author','')}".strip(),
                summary_src=f"Top of r/{sub} in the last 24h (Arctic Shift archive; scores lag live Reddit).",
                metrics={"score": p.get("score") or 0, "comments": p.get("num_comments") or 0, "image": img},
                is_meme=is_meme,
            ))
        all_items.extend(got); notes.append(f"r/{sub} {len(got)}")
    return all_items, notes

NS = {"a": "http://www.w3.org/2005/Atom"}
FEEDS = [
    ("popular", "https://www.reddit.com/r/popular/top/.rss?t=day&limit=25", False, 25),
    ("memes",   "https://www.reddit.com/r/memes/top/.rss?t=day&limit=15", True, 15),
    ("funny",   "https://www.reddit.com/r/funny/top/.rss?t=day&limit=10", True, 10),
]

def parse_feed(xml_text: str, sub: str, is_meme: bool, limit: int) -> list[Item]:
    items = []
    root = ET.fromstring(xml_text)
    for i, e in enumerate(root.findall("a:entry", NS), start=1):
        title = (e.findtext("a:title", default="", namespaces=NS) or "").strip()
        link_el = e.find("a:link", NS)
        url = link_el.get("href") if link_el is not None else ""
        author = (e.findtext("a:author/a:name", default="", namespaces=NS) or "").strip()
        if not title or not url: continue
        content = html.unescape(e.findtext("a:content", default="", namespaces=NS) or "")
        # Prefer the full-res i.redd.it URL (no signature needed); else the
        # complete preview URL including its signed query string.
        im = re.search(r'https://i\.redd\.it/[A-Za-z0-9._~%-]+', content) or \
             re.search(r'https://preview\.redd\.it/[^\s"<>]+', content)
        items.append(Item(
            platform="reddit", title=title, url=url, rank=i, list_size=limit,
            author=f"r/{sub} {author}".strip(),
            summary_src=f"Top of r/{sub} today on Reddit.",
            metrics={"image": im.group(0) if im else ""},
            is_meme=is_meme or sub == "memes",
        ))
        if len(items) >= limit: break
    return items

def collect(limit: int = 40):
    arc_items, arc_notes = collect_arctic()
    if arc_items:
        return arc_items[:limit], ("LIMITED — Arctic Shift archive (Reddit RSS ended Nov 13, 2026; "
                                    "no r/popular; scores lag): " + ", ".join(arc_notes))
    all_items, notes = [], []
    for sub, url, is_meme, lim in FEEDS:
        r = fetch(url)
        if not r.ok and "429" in r.error:  # Reddit burst-limits RSS too; one long backoff
            time.sleep(45)
            r = fetch(url)
        if not r.ok:
            notes.append(f"r/{sub} FAILED ({r.error})")
        else:
            try:
                got = parse_feed(r.text, sub, is_meme, lim)
                all_items.extend(got); notes.append(f"r/{sub} {len(got)}")
            except ET.ParseError as e:
                notes.append(f"r/{sub} FAILED (RSS parse: {e})")
        time.sleep(8)  # Reddit rate-limits bursts (429s) — pace the feeds
    status = ("OK — " + ", ".join(notes)) if all_items else \
             ("FAILED — arctic: " + "; ".join(arc_notes) + " | rss: " + "; ".join(notes))
    return all_items[:limit], status
