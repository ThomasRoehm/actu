import datetime
import json
import unittest
from unittest.mock import patch

from scripts.mangas import release_watch, UTC


def response(number):
    return json.dumps({"status": 200, "data": [
        {"id": 789, "state": "active", "total_chapters": 999},
        {"id": 123, "state": "active", "total_chapters": number},
    ]})


class ReleaseWatchTests(unittest.TestCase):
    now = datetime.datetime(2026, 12, 31, tzinfo=UTC)
    selection = [{"slug": "one", "mangaBakaId": 123, "source": "comix"},
                 {"slug": "two", "source": "otl"}]
    items = [{"slug": "one", "chapter": "Chapter 42"}]

    @patch("scripts.mangas.fetch")
    def test_only_higher_total_alerts_and_confirmation_clears_it(self, fetch):
        fetch.return_value = response(44)
        watch = release_watch(self.selection, self.items, {}, self.now)
        self.assertEqual(watch["alerts"], [{"id": 123, "slug": "one", "number": "44"}])
        confirmed = [{"slug": "one", "chapter": "Chapter 44.5"}]
        self.assertEqual(release_watch(self.selection, confirmed, watch, self.now)["alerts"], [])
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[0], "https://api.mangabaka.org/v2/series/batch?id=123")
        self.assertEqual(self.items[0]["chapter"], "Chapter 42")

    @patch("scripts.mangas.fetch")
    def test_unavailable_total_preserves_watch_and_recovery(self, fetch):
        fetch.return_value = response("43")
        watch = release_watch(self.selection, self.items, {}, self.now)
        fetch.return_value = response(None)
        failed = release_watch(self.selection, self.items, watch, self.now + datetime.timedelta(minutes=30))
        self.assertEqual(failed["lastSuccessAt"], watch["lastSuccessAt"])
        self.assertEqual(failed["alerts"], watch["alerts"])
        fetch.return_value = response(41)
        recovered = release_watch(self.selection, self.items, failed, self.now + datetime.timedelta(hours=1))
        self.assertFalse(recovered["alerts"])
        self.assertEqual(recovered["lastSuccessAt"], recovered["checkedAt"])

    @patch("scripts.mangas.fetch")
    def test_previous_provider_not_reused(self, fetch):
        fetch.side_effect = TimeoutError()
        previous = {"alerts": [{"id": 123, "number": "45"}], "lastSuccessAt": self.now.isoformat()}
        watch = release_watch(self.selection, self.items, previous, self.now)
        self.assertFalse(watch["alerts"])
        self.assertIsNone(watch.get("lastSuccessAt"))
