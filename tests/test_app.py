import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db  # noqa: E402
from app import create_app  # noqa: E402
from utils import base62_decode, base62_encode, is_valid_alias, is_valid_url  # noqa: E402


class ShortenerTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.app = create_app({"TESTING": True, "DATABASE": self.path, "RATE_LIMIT": 100})
        self.client = self.app.test_client()

    def tearDown(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(self.path + suffix)
            except FileNotFoundError:
                pass

    def shorten(self, **body):
        return self.client.post("/api/shorten", json=body)

    # ---- helpers / utils -------------------------------------------------
    def test_base62_roundtrip(self):
        for n in (0, 1, 61, 62, 12345, 10**9):
            self.assertEqual(base62_decode(base62_encode(n)), n)

    def test_url_validation(self):
        self.assertTrue(is_valid_url("https://example.com/path?q=1"))
        self.assertFalse(is_valid_url("javascript:alert(1)"))
        self.assertFalse(is_valid_url("ftp://example.com"))
        self.assertFalse(is_valid_url("not a url"))
        self.assertFalse(is_valid_url("https://" + "a" * 3000 + ".com"))
        self.assertFalse(is_valid_url("https://user:pass@example.com"))
        self.assertFalse(is_valid_url("https://example.com:99999"))
        self.assertFalse(is_valid_url("https://example.com/has space"))

    def test_alias_validation(self):
        self.assertTrue(is_valid_alias("my-link_1"))
        self.assertFalse(is_valid_alias("ab"))
        self.assertFalse(is_valid_alias("has space"))
        self.assertFalse(is_valid_alias("api"))

    # ---- create ----------------------------------------------------------
    def test_shorten_returns_code_and_url(self):
        res = self.shorten(url="https://example.com/long")
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertGreaterEqual(len(data["code"]), 5)
        self.assertTrue(data["short_url"].endswith("/" + data["code"]))

    def test_codes_are_unique(self):
        codes = {self.shorten(url=f"https://example.com/{i}").get_json()["code"] for i in range(20)}
        self.assertEqual(len(codes), 20)

    def test_invalid_inputs_rejected(self):
        self.assertEqual(self.shorten(url="javascript:alert(1)").status_code, 400)
        self.assertEqual(self.shorten(url="").status_code, 400)
        self.assertEqual(self.shorten(url="https://a.com", alias="api").status_code, 400)
        self.assertEqual(self.shorten(url="https://a.com", expires_in_hours=-5).status_code, 400)
        self.assertEqual(self.shorten(url="https://a.com", expires_in_hours="abc").status_code, 400)
        bad = self.client.post("/api/shorten", data="not json", content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_custom_alias_and_conflict(self):
        self.assertEqual(self.shorten(url="https://a.com", alias="my-link").status_code, 201)
        dup = self.shorten(url="https://b.com", alias="my-link")
        self.assertEqual(dup.status_code, 409)

    def test_auto_code_survives_alias_collision(self):
        # Take the exact code the next auto-generated link would get.
        taken = base62_encode(2 + 100_000_000)
        self.assertEqual(self.shorten(url="https://a.com", alias=taken).status_code, 201)
        res = self.shorten(url="https://b.com")
        self.assertEqual(res.status_code, 201)
        self.assertNotEqual(res.get_json()["code"], taken)

    # ---- redirect --------------------------------------------------------
    def test_redirect_and_click_count(self):
        code = self.shorten(url="https://example.com/target").get_json()["code"]
        res = self.client.get(f"/{code}")
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers["Location"], "https://example.com/target")
        self.client.get(f"/{code}")
        stats = self.client.get(f"/api/stats/{code}").get_json()
        self.assertEqual(stats["total_clicks"], 2)

    def test_unknown_code_404(self):
        self.assertEqual(self.client.get("/doesnotexist").status_code, 404)
        self.assertEqual(self.client.get("/api/stats/doesnotexist").status_code, 404)

    def test_expired_link_returns_410(self):
        code = self.shorten(url="https://a.com", expires_in_hours=1).get_json()["code"]
        self.assertEqual(self.client.get(f"/{code}").status_code, 302)
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
        conn = sqlite3.connect(self.path)
        conn.execute("UPDATE urls SET expires_at = ? WHERE code = ?", (past, code))
        conn.commit()
        conn.close()
        self.app.cache.delete(f"url:{code}")
        self.assertEqual(self.client.get(f"/{code}").status_code, 410)

    # ---- caching ---------------------------------------------------------
    def test_second_redirect_is_served_from_cache(self):
        code = self.shorten(url="https://a.com").get_json()["code"]
        calls = []
        original = db.get_url
        db.get_url = lambda c: (calls.append(c), original(c))[1]
        try:
            self.client.get(f"/{code}")  # miss -> DB
            self.client.get(f"/{code}")  # hit  -> cache
            self.client.get(f"/{code}")  # hit  -> cache
        finally:
            db.get_url = original
        self.assertEqual(len(calls), 1)
        # clicks are still recorded even on cache hits
        self.assertEqual(self.client.get(f"/api/stats/{code}").get_json()["total_clicks"], 3)

    # ---- rate limiting ---------------------------------------------------
    def test_rate_limit(self):
        app = create_app({"TESTING": True, "DATABASE": self.path, "RATE_LIMIT": 3, "RATE_WINDOW": 60})
        client = app.test_client()
        codes = [client.post("/api/shorten", json={"url": "https://a.com"}).status_code for _ in range(5)]
        self.assertEqual(codes, [201, 201, 201, 429, 429])
        res = client.post("/api/shorten", json={"url": "https://a.com"})
        self.assertIn("Retry-After", res.headers)

    # ---- analytics -------------------------------------------------------
    def test_stats_breakdown(self):
        code = self.shorten(url="https://a.com").get_json()["code"]
        self.client.get(f"/{code}", headers={"Referer": "https://news.ycombinator.com"})
        self.client.get(f"/{code}", headers={"Referer": "https://news.ycombinator.com"})
        self.client.get(f"/{code}")
        stats = self.client.get(f"/api/stats/{code}").get_json()
        self.assertEqual(stats["total_clicks"], 3)
        self.assertEqual(stats["top_referrers"][0], {"referrer": "https://news.ycombinator.com", "clicks": 2})
        self.assertEqual(stats["top_referrers"][1], {"referrer": "direct", "clicks": 1})
        self.assertEqual(stats["clicks_by_day"][0]["clicks"], 3)

    def test_health_and_index(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("X-Content-Type-Options", home.headers)
        self.assertEqual(self.client.get("/health").get_json(), {"status": "ok", "database": "ok"})


if __name__ == "__main__":
    unittest.main()
