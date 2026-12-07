#!/usr/bin/env python3
"""Generate today's Why It Spread post from the latest tracker digest.

Reads digests/YYYY-MM-DD.json (produced by the daily tracker run), picks the
top qualifying specimen — mirroring the publication's basic pick logic:
a >=3-platform cluster or V >= 60 qualifies; among qualifiers, cross-platform
clusters rank first, then raw virality score — and writes a post skeleton in
the publication's format to substack/posts/YYYY-MM-DD.md.

No LLM calls: narrative sections are honest template text built from the
item's real data fields (title, platform, rank, metrics, links, cluster).

If a file already exists at the target path it is left untouched — a
human-edited post placed there is published as-is by publish.py.

Usage:
    python3 make_post.py [--date YYYY-MM-DD] [--digest PATH]
Stdlib only.
"""

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DIGESTS = REPO / "digests"
POSTS = HERE / "posts"

DISCLOSURE = (
    "*Disclosure: this edition was generated automatically from US Virality "
    "Tracker data by a script in the virality-tracker repo — no LLM wrote it "
    "and no human reviewed it before publication. Figures are the tracker's "
    "own snapshot for the day.*"
)


def today_pt() -> str:
    return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()


def load_digest(digest_date: str) -> dict:
    path = DIGESTS / f"{digest_date}.json"
    if not path.exists():
        # Fall back to the newest digest not after the requested date.
        candidates = sorted(DIGESTS.glob("*.json"))
        candidates = [c for c in candidates if c.stem <= digest_date]
        if not candidates:
            raise FileNotFoundError(f"No digest found for {digest_date}")
        path = candidates[-1]
    return json.loads(path.read_text())


def pick_specimen(digest: dict):
    """Return (item, cluster_platforms) for the day's pick, or None."""
    items = {i["uid"]: i for i in digest.get("items", [])}
    qualified = [items[u] for u in digest.get("qualified_uids", []) if u in items]
    if not qualified:
        qualified = [i for i in items.values() if (i.get("virality") or 0) >= 60]

    cluster_platforms = {}
    for cluster in digest.get("clusters", []):
        plats = cluster.get("platforms", [])
        for uid in cluster.get("uids", []):
            if len(plats) > len(cluster_platforms.get(uid, [])):
                cluster_platforms[uid] = plats

    def rank_key(item):
        plats = cluster_platforms.get(item["uid"], [item["platform"]])
        is_cluster = 1 if len(plats) >= 3 else 0
        return (is_cluster, len(plats), item.get("virality") or 0)

    if not qualified:
        return None, []
    best = max(qualified, key=rank_key)
    return best, cluster_platforms.get(best["uid"], [best["platform"]])


def _short_status(status: str) -> str:
    short = status.split("—")[0].strip()
    if short.count("(") > short.count(")"):
        short += ")"
    return short


def fmt_num(n) -> str:
    if n is None:
        return ""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} million"
    if n >= 1_000:
        return f"{n / 1_000:.1f} thousand"
    return str(int(n))


def stats_line(item: dict, platforms) -> str:
    m = item.get("metrics", {})
    bits = []
    if m.get("views"):
        bits.append(f"{fmt_num(m['views'])} views")
    if m.get("likes"):
        bits.append(f"{fmt_num(m['likes'])} likes")
    if m.get("comments"):
        bits.append(f"{fmt_num(m['comments'])} comments")
    if m.get("tweet_volume"):
        bits.append(f"{fmt_num(m['tweet_volume'])} posts on X")
    stat = "; ".join(bits) if bits else "metrics in the tracker snapshot below"
    plat_txt = ", ".join(platforms)
    return (
        f"\"{item['title']}\" — ranked #{item.get('rank', '?')} on "
        f"{item['platform']} in the US in our cross-platform tracker, with a "
        f"virality score of {item.get('virality', '?')} ({item.get('tier', '')}) "
        f"and {stat}. It surfaced across: {plat_txt}."
    )


def build_payload(digest: dict, digest_date: str) -> dict:
    """Compact input payload for generate.py: ONLY the selected specimen's
    data plus one-line runner-ups — never the whole digest. This is what
    keeps the generation call's input tokens small and visible."""
    item, platforms = pick_specimen(digest)
    if item is None:
        raise ValueError("Digest has no qualifying items (V>=60 or clustered)")
    m = item.get("metrics", {})
    metrics = {k: m[k] for k in ("views", "likes", "comments", "tweet_volume")
               if m.get(k)}
    items = {i["uid"]: i for i in digest.get("items", [])}
    runner_ups = []
    others = [items[u] for u in digest.get("qualified_uids", [])
              if u in items and u != item["uid"]]
    others.sort(key=lambda i: i.get("virality") or 0, reverse=True)
    for o in others[:3]:
        runner_ups.append(
            f"{o['title']} — {o['platform']}, V{o.get('virality', '?')}, "
            f"#{o.get('rank', '?')}"
        )
    return {
        "date": digest_date,
        "specimen": {
            "title": item["title"],
            "platform": item["platform"],
            "rank": item.get("rank"),
            "list_size": item.get("list_size"),
            "author": item.get("author", ""),
            "url": item.get("url", ""),
            "summary": (item.get("summary_src") or "").strip(),
            "virality": item.get("virality"),
            "tier": item.get("tier", ""),
            "metrics": metrics,
            "cluster_platforms": platforms,
            "is_meme": bool(item.get("is_meme")),
        },
        "runner_ups": runner_ups,
        "coverage": [
            f"{c['platform']}: {_short_status(c['status'])}"
            for c in digest.get("coverage", [])
        ],
        "tracker_url": "https://sanzgiri.github.io/virality-tracker/",
    }


def build_post(digest: dict, digest_date: str) -> str:
    item, platforms = pick_specimen(digest)
    if item is None:
        raise ValueError("Digest has no qualifying items (V>=60 or clustered)")
    pretty_date = datetime.strptime(digest_date, "%Y-%m-%d").strftime("%B %-d, %Y")
    title = f"{item['title']} — Why It Spread"
    summary = (item.get("summary_src") or "").strip()
    sources = (
        f"*Sources: US Virality Tracker daily digest, {pretty_date} "
        f"(\"{item['title']}\" V{item.get('virality', '?')} "
        f"{item.get('tier', '')}, #{item.get('rank', '?')} on "
        f"{item['platform']}); tracker data: "
        f"https://sanzgiri.github.io/virality-tracker/*"
    )
    lines = [
        f"# {title}",
        "",
        "## The Specimen",
        "",
        stats_line(item, platforms),
        "",
        f"See it here: {item.get('url', '')}",
        "",
        "## Where Did This Come From?",
        "",
        (f"{summary} " if summary else "")
        + f"The tracker picked it up on {item['platform']}"
        + (f" from {item['author']}" if item.get("author") else "")
        + f", ranked #{item.get('rank', '?')} of {item.get('list_size', '?')} "
          f"in its US list for {pretty_date}. The full day's data, including "
          f"every platform's snapshot, is in the digest linked in Sources.",
        "",
        "## Why Now?",
        "",
        f"It qualified for today's edition under the tracker's own rules: "
        f"virality score {item.get('virality', '?')} (the publication's "
        f"threshold is V >= 60) across {len(platforms)} platform(s) — "
        f"{', '.join(platforms)}. Slow-burn items and one-platform spikes "
        f"both appear in the tracker daily; this is the one that combined "
        f"reach, velocity and spread for {pretty_date}.",
        "",
        "## What It Says About Us",
        "",
        "**We pass on what lets us say something about ourselves.** The "
        "tracker's numbers can show that an item spread; the honest reading "
        "of *why* needs a human, and this automated edition won't invent "
        "one. What the data does say: of everything Americans pushed around "
        f"the internet on {pretty_date}, this is the item that travelled "
        "furthest across platforms — and things travel when people find "
        "themselves in them.",
        "",
        "## The Check",
        "",
        f"Coverage for {pretty_date}: "
        + "; ".join(
            f"{c['platform']}: {_short_status(c['status'])}"
            for c in digest.get("coverage", [])
        )
        + ". Figures above are the tracker's snapshot at collection time "
          "and lag real-time counts on fast-moving items.",
        "",
        "**Confidence: Suggestive.** The spread itself is measured; the "
        "interpretation is deliberately left light in this automated edition.",
        "",
        sources,
        "",
        DISCLOSURE,
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=None,
                    help="Post date (default: today, America/Los_Angeles)")
    ap.add_argument("--digest", default=None,
                    help="Digest JSON path (default: digests/<date>.json)")
    args = ap.parse_args(argv)

    post_date = args.date or today_pt()
    out = POSTS / f"{post_date}.md"
    if out.exists():
        print(f"SKIP: {out} already exists — leaving it untouched "
              f"(human-edited posts are published as-is).")
        return 0

    if args.digest:
        digest = json.loads(Path(args.digest).read_text())
        digest_date = digest.get("date", post_date)
    else:
        digest = load_digest(post_date)
        digest_date = digest.get("date", post_date)

    try:
        post = build_post(digest, digest_date)
    except ValueError as e:
        print(f"SKIP: {e}")
        return 0
    POSTS.mkdir(parents=True, exist_ok=True)
    out.write_text(post)
    print(f"WROTE: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
