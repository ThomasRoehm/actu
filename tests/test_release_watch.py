import datetime
import unittest
from unittest.mock import patch

from scripts.mangas import release_watch, UTC


def entry(series, chapter, day="2026-12-30"):
    return f"""<item><title>[Group] Same title c.{chapter}</title>
    <description>{day}&lt;br /&gt;&lt;a href="https://www.mangaupdates.com/series.html?id={series}"&gt;Same title&lt;/a&gt;</description></item>"""


class ReleaseWatchTests(unittest.TestCase):
    now = datetime.datetime(2026, 12, 31, tzinfo=UTC)
    selection = [{"slug": "one", "muId": 123, "source": "comix"}]
    items = [{"slug": "one", "chapter": "Chapter 42"}]

    @patch("scripts.mangas.fetch")
    def test_only_newer_matching_releases_and_confirmation(self, fetch):
        entries = [entry(123, "42"), entry(456, "100"), entry(123, "43-44"),
                   entry(123, "44.5"), entry(123, "99", "2026-10-01")]
        fetch.return_value = ("<rss><channel>" + "".join(entries) + "</channel></rss>").encode()
        watch = release_watch(self.selection, self.items, {}, self.now)
        self.assertEqual([a["number"] for a in watch["alerts"]], ["44.5"])
        confirmed = [{"slug": "one", "chapter": "Chapter 44.5"}]
        self.assertEqual(release_watch(self.selection, confirmed, watch, self.now)["alerts"], [])

    @patch("scripts.mangas.fetch")
    def test_failed_feed_preserves_recent_alert_then_expires(self, fetch):
        fetch.return_value = ("<rss><channel>" + entry(123, "43") + "</channel></rss>").encode()
        watch = release_watch(self.selection, self.items, {}, self.now)
        fetch.return_value = b"<html/>"
        failed = release_watch(self.selection, self.items, watch, self.now + datetime.timedelta(hours=1))
        self.assertEqual(failed["lastSuccessAt"], watch["lastSuccessAt"])
        self.assertEqual(failed["alerts"], watch["alerts"])
        expired = release_watch(self.selection, self.items, failed, self.now + datetime.timedelta(days=7))
        self.assertFalse(expired["alerts"])
