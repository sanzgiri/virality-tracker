"""Offline tests for generate.py — the Gemini HTTP call is mocked.
No network, no API key. Run: python3 -m unittest discover -s substack/tests -v
"""
import io
import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

SUBSTACK_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SUBSTACK_DIR))

import generate  # noqa: E402
import make_post  # noqa: E402
from test_substack import FIXTURE  # noqa: E402

CANNED_POST = """# A Video Everyone Is Passing Around

## The Specimen

"A Very Viral Video" — #1 on YouTube, 5.0 million views.

## Where Did This Come From?

It was posted by Creator and picked up by the tracker.

## Why Now?

It crossed three platforms at once.

## What It Says About Us

**We share what gathers us.** The cluster says so.

## The Check

Warm: it travelled. Honest: counts lag.

**Confidence: Suggestive.** The spread is measured, the meaning is a read.

*Sources: US Virality Tracker daily digest, December 6, 2026 ("A Very Viral Video" V82.5 Viral, #1 on youtube); tracker data: https://sanzgiri.github.io/virality-tracker/*

*Disclosure: this edition was drafted by AI (Google Gemini) from US Virality Tracker data and published automatically without human review.*
"""


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_urlopen_factory(captured):
    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["headers"] = dict(req.header_items())
        captured["body"] = json.loads(req.data.decode())
        response = {
            "candidates": [{"content": {"parts": [{"text": CANNED_POST}]}}],
            "usageMetadata": {"promptTokenCount": 812,
                              "candidatesTokenCount": 1904,
                              "totalTokenCount": 2716},
        }
        return FakeResponse(json.dumps(response).encode())
    return fake_urlopen


class GenerateGeminiTest(unittest.TestCase):
    def test_request_shape_and_post_written(self):
        payload = make_post.build_payload(FIXTURE, "2026-12-06")
        captured = {}
        with mock.patch.object(urllib.request, "urlopen",
                               fake_urlopen_factory(captured)):
            text, usage = generate.call_gemini(
                "gemini-2.5-flash", payload, "test-key")
        # Request shape
        self.assertIn("/models/gemini-2.5-flash:generateContent",
                      captured["url"])
        body = captured["body"]
        self.assertIn("systemInstruction", body)
        self.assertIn("Why It Spread", body["systemInstruction"]["parts"][0]["text"])
        cfg = body["generationConfig"]
        self.assertEqual(cfg["maxOutputTokens"], 4000)
        self.assertEqual(cfg["thinkingConfig"]["thinkingBudget"], 0)
        self.assertAlmostEqual(cfg["temperature"], 0.7)
        # User content is ONLY the compact payload: specimen present,
        # and small (a full digest would be far larger).
        user_text = body["contents"][0]["parts"][0]["text"]
        self.assertIn("A Very Viral Video", user_text)
        self.assertLess(len(user_text), 3000)
        # Response parsed + usage surfaced
        self.assertTrue(generate.valid_post(text))
        self.assertEqual(usage["tokens_in"], 812)
        self.assertEqual(usage["tokens_out"], 1904)
        self.assertEqual(usage["model"], "gemini-2.5-flash")

    def test_main_writes_post_and_meta_with_mocked_api(self):
        with tempfile.TemporaryDirectory() as td:
            posts = Path(td)
            digest_file = posts / "digest.json"
            digest_file.write_text(json.dumps(FIXTURE))
            orig_posts, orig_env = make_post.POSTS, dict(generate.os.environ)
            make_post.POSTS = posts
            generate.os.environ["GEMINI_API_KEY"] = "test-key"
            captured = {}
            try:
                with mock.patch.object(urllib.request, "urlopen",
                                       fake_urlopen_factory(captured)):
                    rc = generate.main(["--date", "2026-12-06",
                                        "--digest", str(digest_file)])
            finally:
                make_post.POSTS = orig_posts
                generate.os.environ.clear()
                generate.os.environ.update(orig_env)
            self.assertEqual(rc, 0)
            post = (posts / "2026-12-06.md").read_text()
            for section in generate.REQUIRED_SECTIONS:
                self.assertIn(section, post)
            meta = json.loads((posts / "2026-12-06.meta.json").read_text())
            self.assertEqual(meta["generator"], "gemini")
            self.assertEqual(meta["tokens_in"], 812)
            self.assertEqual(meta["tokens_out"], 1904)

    def test_no_key_falls_back_to_template(self):
        with tempfile.TemporaryDirectory() as td:
            posts = Path(td)
            digest_file = posts / "digest.json"
            digest_file.write_text(json.dumps(FIXTURE))
            orig_posts = make_post.POSTS
            make_post.POSTS = posts
            env = dict(generate.os.environ)
            generate.os.environ.pop("GEMINI_API_KEY", None)
            try:
                rc = generate.main(["--date", "2026-12-06",
                                    "--digest", str(digest_file)])
            finally:
                make_post.POSTS = orig_posts
                generate.os.environ.clear()
                generate.os.environ.update(env)
            self.assertEqual(rc, 0)
            meta = json.loads((posts / "2026-12-06.meta.json").read_text())
            self.assertEqual(meta["generator"], "template")


if __name__ == "__main__":
    unittest.main()
