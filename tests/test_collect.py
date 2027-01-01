import datetime
import urllib.request
import unittest

from scripts.collect import FeedRedirect, article, canonical_url, fetch, merge_articles, parse_date, parse_feed


class CollectionTests(unittest.TestCase):
    source = {"id": "test", "name": "Test"}

    def test_bd_keeps_only_latest_without_48_hour_limit(self):
        older = {"source": "bd", "title": "Old", "url": "https://example.com/old", "publishedAt": "2025-01-01T00:00:00+00:00"}
        latest = dict(older, url="https://example.com/latest", publishedAt="2026-01-01T00:00:00+00:00")
        news = dict(latest, source="tech", url="https://example.com/tech")
        result = merge_articles([older, latest, news], [], {"bd", "tech"}, datetime.datetime(2026, 10, 24, tzinfo=datetime.timezone.utc), {"bd"})
        self.assertEqual(result, [latest])

    def test_rss_date_offset_and_html_title(self):
        content = b'<rss><channel><item><title>A &amp;amp; B</title><link>https://example.com/a?utm_source=rss</link><pubDate>Fri, 23 Oct 2026 18:00:00 +0200</pubDate></item></channel></rss>'
        item = parse_feed(content, self.source)[0]
        self.assertEqual(item["title"], "A & B")
        self.assertEqual(item["url"], "https://example.com/a")
        self.assertEqual(item["publishedAt"], "2026-10-23T16:00:00+00:00")

    def test_atom_alternate_link_and_original_date(self):
        content = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Title</title><link rel="self" href="https://example.com/api"/><link href="https://example.com/article"/><published>2026-10-22T12:00:00Z</published><updated>2026-10-23T12:00:00Z</updated></entry></feed>'
        item = parse_feed(content, self.source)[0]
        self.assertEqual(item["url"], "https://example.com/article")
        self.assertEqual(item["publishedAt"], "2026-10-22T12:00:00+00:00")

    def test_missing_dates_and_unsafe_urls_are_rejected(self):
        self.assertIsNone(parse_date("not a date"))
        self.assertIsNone(parse_date("2026-10-23"))
        self.assertIsNone(article(self.source, "Title", "javascript:alert(1)", "2026-10-23T12:00:00Z"))

    def test_malformed_and_credential_urls_do_not_break_feed(self):
        for url in ["https://[broken/path", "https://example.com:wrong/a", "https://user:password@example.com/a", "file:///tmp/a"]:
            self.assertIsNone(canonical_url(url))
        content = b'<rss><channel><item><title>Broken</title><link>https://[broken</link><pubDate>Fri, 23 Oct 2026 18:00:00 +0200</pubDate></item><item><title>Valid</title><link>https://example.com/a</link><pubDate>Fri, 23 Oct 2026 18:00:00 +0200</pubDate></item></channel></rss>'
        self.assertEqual([item["title"] for item in parse_feed(content, self.source)], ["Valid"])

    def test_rolling_window_deduplication_and_retention(self):
        now = datetime.datetime(2026, 10, 23, 12, tzinfo=datetime.timezone.utc)
        def item(hours, path):
            return article(self.source, path, "https://example.com/" + path, (now - datetime.timedelta(hours=hours)).isoformat())
        old = [item(49, "old"), item(12, "retained"), item(24, "duplicate"), item(-1, "future")]
        new = [item(24, "duplicate"), item(0, "new"), item(48, "boundary")]
        result = merge_articles(old, new, {"test"}, now)
        self.assertEqual([entry["title"] for entry in result], ["new", "retained", "duplicate", "boundary"])

    def test_duplicate_keeps_latest_date_and_accepts_title_corrections(self):
        now = datetime.datetime(2026, 10, 23, 12, tzinfo=datetime.timezone.utc)
        latest = article(self.source, "Original", "https://example.com/a", now.isoformat())
        older = dict(latest, publishedAt="2026-10-23T09:00:00Z", url=latest["url"] + "?utm_source=rss")
        corrected = dict(latest, title="Correction")
        self.assertEqual(merge_articles([latest], [older], {"test"}, now), [latest])
        self.assertEqual(merge_articles([latest], [corrected, older], {"test"}, now), [corrected])

    def test_forbidden_xml_declarations(self):
        for encoding in ("utf-8", "utf-16"):
            content = '<!DOCTYPE rss [<!ENTITY x "test">]><rss>&x;</rss>'.encode(encoding)
            with self.assertRaisesRegex(ValueError, "DTD"):
                parse_feed(content, self.source)

    def test_https_redirects_are_limited_to_expected_hosts(self):
        request = urllib.request.Request("https://rss.macg.co/")
        request.set_proxy("proxy.example:8080", "https")
        def redirect(url):
            return FeedRedirect().redirect_request(request, None, 302, "", {}, url)
        for url in ("https://rss.macg.co/feed", "https://cdn.mgig.fr/rss/feed"):
            self.assertEqual(redirect(url).full_url, url)
        for url in ("http://rss.macg.co/", "https://rss.macg.co.evil.example/", "https://localhost/",
                    "https://rss.macg.co@evil.example/", "https://rss.macg.co:8080/"):
            with self.assertRaises(ValueError):
                redirect(url)
        with self.assertRaises(ValueError):
            fetch("file:///example")

    def test_out_of_range_utc_date_is_ignored(self):
        self.assertIsNone(parse_date("0001-01-01T00:00:00+12:00"))


if __name__ == "__main__":
    unittest.main()
