"""Offline tests for the Substack auto-publisher. No network is used:
publish.py is exercised only via --dry-run, and make_post against a fixture.
Run: python3 -m unittest discover -s substack/tests -v
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SUBSTACK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SUBSTACK_DIR))

import make_post  # noqa: E402
import publish  # noqa: E402

FIXTURE = {
    "date": "2026-12-06",
    "coverage": [
        {"platform": "youtube", "status": "OK — 30 trending US videos"},
        {"platform": "x", "status": "OK — 40 US trends"},
    ],
    "items": [
        {"uid": "aaa", "platform": "youtube", "title": "A Very Viral Video",
         "url": "https://www.youtube.com/watch?v=xyz", "rank": 1,
         "list_size": 50, "author": "Creator", "summary_src": "A video.",
         "metrics": {"views": 5000000, "likes": 300000, "comments": 12000},
         "virality": 82.5, "tier": "Viral"},
        {"uid": "bbb", "platform": "x", "title": "Small Trend",
         "url": "https://twitter.com/search?q=x", "rank": 9, "list_size": 50,
         "author": "", "summary_src": "", "metrics": {},
         "virality": 61.0, "tier": "Rising"},
    ],
    "qualified_uids": ["aaa", "bbb"],
    "clusters": [
        {"uids": ["aaa"], "platforms": ["youtube", "tiktok", "x"],
         "label": "A Very Viral Video", "max_virality": 82.5},
    ],
}

REQUIRED_SECTIONS = [
    "## The Specimen", "## Where Did This Come From?", "## Why Now?",
    "## What It Says About Us", "## The Check", "*Sources:", "*Disclosure:",
]


class MakePostTest(unittest.TestCase):
    def test_post_has_all_sections_and_real_stats(self):
        post = make_post.build_post(FIXTURE, "2026-12-06")
        for section in REQUIRED_SECTIONS:
            self.assertIn(section, post)
        self.assertIn("A Very Viral Video", post)      # cluster winner picked
        self.assertIn("5.0 million views", post)       # real metrics rendered
        self.assertIn("https://www.youtube.com/watch?v=xyz", post)

    def test_cluster_beats_higher_single_platform_score(self):
        digest = json.loads(json.dumps(FIXTURE))
        digest["items"][1]["virality"] = 99.0          # X item scores higher
        item, platforms = make_post.pick_specimen(digest)
        self.assertEqual(item["uid"], "aaa")           # but cluster wins
        self.assertGreaterEqual(len(platforms), 3)

    def test_existing_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            posts = Path(td)
            target = posts / "2026-12-06.md"
            target.write_text("human edited")
            orig = make_post.POSTS
            make_post.POSTS = posts
            try:
                rc = make_post.main(["--date", "2026-12-06"])
            finally:
                make_post.POSTS = orig
            self.assertEqual(rc, 0)
            self.assertEqual(target.read_text(), "human edited")


class PublishDryRunTest(unittest.TestCase):
    def test_dry_run_builds_payload_without_network(self):
        with tempfile.TemporaryDirectory() as td:
            post = Path(td) / "post.md"
            post.write_text(
                "# A Test Title — Why It Spread\n\n"
                "## The Specimen\n\n"
                "Something **bold** and *italic* with a "
                "[link](https://example.com).\n\n"
                "- one\n- two\n\n"
                "## The Check\n\nDone.\n"
            )
            out = subprocess.run(
                [sys.executable, str(SUBSTACK_DIR / "publish.py"),
                 str(post), "--dry-run"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(out.returncode, 0, out.stderr)
            data = json.loads(out.stdout)
            self.assertEqual(data["slug"], "a-test-title-why-it-spread")
            payload = data["payload"]
            self.assertEqual(payload["draft_title"],
                             "A Test Title — Why It Spread")
            self.assertEqual(payload["audience"], "everyone")
            doc = json.loads(payload["draft_body"])
            self.assertEqual(doc["type"], "doc")
            kinds = [n["type"] for n in doc["content"]]
            self.assertIn("heading", kinds)
            self.assertIn("bullet_list", kinds)

    def test_dedupe_registry(self):
        reg = {"posts": [{"slug": "abc", "url": "https://x", "title": "t",
                          "published_date": "2026-12-01"}]}
        self.assertTrue(publish.already_published(reg, "abc"))
        self.assertFalse(publish.already_published(reg, "def"))


if __name__ == "__main__":
    unittest.main()
