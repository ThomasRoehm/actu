import json
import datetime
import unittest
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from scripts.collect import merge_articles
from scripts.mangas import main, chapter_list, collect_manga, otl_publication_dates, recently_checked


class MangaTests(unittest.TestCase):
    manga = {"slug": "example.123", "title": "Example", "source": "otl", "pageUrl": "https://otl.moe/series/example/"}
    now = datetime.datetime(2026, 10, 24, tzinfo=datetime.timezone.utc)

    @patch("scripts.mangas.fetch")
    def test_comix_migration_refresh_and_failure(self, fetch):
        page = "https://comix.ws/title/abc-example"
        manga = dict(self.manga, source="comix", pageUrl=page)
        previous = {"chapter": "Chapter 12: Test", "publishedDate": "2026-10-19",
                    "pageUrl": "https://example.com/previous", "checkedAt": self.now.isoformat()}
        def response(number):
            detail = {"title": "Titre Comix", "hid": "abc", "url": "/title/abc-example", "hasChapters": True, "latestChapter": number}
            data = {"queries": {"other": {"latestChapter": 99}, '["manga","detail","abc"]': detail}}
            return b'<script type="application/json" id="initial-data">' + json.dumps(data).encode() + b'</script>'

        fetch.return_value = response(12)
        saved = collect_manga(manga, previous, self.now)
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["publishedDate"], previous["publishedDate"])
        self.assertEqual(saved["url"], page)
        self.assertEqual(collect_manga(manga, saved, self.now), saved)
        fetch.assert_called_once_with(page)
        later = self.now + datetime.timedelta(minutes=30)
        fetch.return_value = response(12.5)
        fresh = collect_manga(manga, saved, later)
        self.assertEqual(fresh["chapter"], "Chapter 12.5")
        self.assertIsNone(fresh["publishedDate"])
        self.assertEqual(fresh["firstSeenAt"], later.isoformat())
        fetch.return_value = response(13).replace(b"abc-example", b"abc-renamed")
        renamed = collect_manga(manga, fresh, later + datetime.timedelta(hours=1))
        self.assertEqual(renamed["pageUrl"], "https://comix.ws/title/abc-renamed")
        self.assertEqual(renamed["chapter"], "Chapter 13")
        self.assertTrue(recently_checked(manga, renamed, later + datetime.timedelta(hours=1)))
        fetch.return_value = response(11)
        corrected = collect_manga(manga, fresh, later + datetime.timedelta(hours=1))
        self.assertEqual(corrected["chapter"], "Chapter 11")
        self.assertNotIn("firstSeenAt", corrected)
        self.assertEqual(saved["chapter"], "Chapter 12")
        self.assertEqual(saved["title"], "Titre Comix")
        for invalid in [response(0), b"<html></html>", response(15).replace(b"abc", b"xyz")]:
            fetch.return_value = invalid
            failed = collect_manga(manga, fresh, later + datetime.timedelta(hours=1))
            self.assertFalse(failed["ok"])
            self.assertEqual(failed["title"], "Titre Comix")
            self.assertEqual(failed["chapter"], fresh["chapter"])
            self.assertEqual(failed["lastSuccessAt"], fresh["lastSuccessAt"])

    def test_comix_refusal_stops_batch_without_losing_chapters(self):
        selection = [dict(self.manga, slug=slug, source="comix", pageUrl="https://comix.ws/title/"+slug)
                     for slug in ("abc-first", "def-second")]
        saved = [dict(m, chapter="Chapter 7", url=m["pageUrl"]) for m in selection]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            (root / "mangas.json").write_text(json.dumps(selection))
            target = root / "data/mangas.json"
            target.write_text(json.dumps({"mangas": saved}))
            with patch("scripts.mangas.ROOT", root), patch("scripts.mangas.time.sleep"), patch(
                "scripts.mangas.fetch", side_effect=HTTPError("", 403, "Forbidden", {}, None)
            ) as request:
                main()
                main()
            request.assert_called_once_with(selection[0]["pageUrl"])
            results = json.loads(target.read_text())["mangas"]
            self.assertEqual([m["chapter"] for m in results], ["Chapter 7", "Chapter 7"])
            self.assertFalse(any(m["ok"] for m in results))

    @patch("scripts.mangas.fetch")
    def test_mangadex_english_hosted_only(self, fetch):
        page = "https://mangadex.org/title/72331318-7f5e-44b3-8510-12133149fde3"
        manga = dict(self.manga, source="mangadex", pageUrl=page)

        def chapter(number, **attrs):
            return {"id": "af3ef7a7-1ce8-449e-a5c6-54dc622c0715",
                    "attributes": {"translatedLanguage": "en", "pages": 12, "chapter": number,
                                   "readableAt": "2026-10-20T05:30:00Z", **attrs}}

        fetch.return_value = json.dumps({"data": [
            chapter("16", externalUrl="https://example.org"), chapter("15", translatedLanguage="fr"),
            chapter("14", isUnavailable=True), chapter("13", pages=0), chapter("12.5"), chapter("9")
        ]})
        old = dict(source="comix", pageUrl="https://comix.ws/title/old", chapter="Chapter 12",
                   checkedAt=self.now.isoformat())
        result = collect_manga(manga, old, self.now)
        self.assertEqual(result["chapter"], "Chapter 12.5")
        self.assertEqual(result["url"], page)
        self.assertEqual(result["source"], "mangadex")
        self.assertEqual(result["publishedDate"], "2026-10-20")
        self.assertEqual(collect_manga(manga, result, self.now), result)
        self.assertEqual(fetch.call_count, 1)
        later = self.now + datetime.timedelta(minutes=30)
        for data in ([], [chapter("12")]):
            fetch.return_value = json.dumps({"data": data})
            failed = collect_manga(manga, result, later)
            self.assertFalse(failed["ok"])
            self.assertEqual(failed["chapter"], "Chapter 12.5")
            self.assertEqual(failed["lastSuccessAt"], result["lastSuccessAt"])

    def test_unrelated_links_are_rejected(self):
        with self.assertRaises(ValueError):
            chapter_list(b'<tr><a href="https://evil.example/c99">Chapter 99</a></tr>', self.manga)

    def test_otl_selects_highest_chapter_in_either_order(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        links = [b'<a class="chapter-title" href="/read/example/9">Chapter 9</a>', b'<a href="/read/example/10.5" class="chapter-title">Chapter 10.5 &amp; more</a>']
        for content in (b''.join(links), b''.join(reversed(links))):
            result = chapter_list(content, manga)[0]
            self.assertEqual(result, {"chapter": "Chapter 10.5 & more", "url": "https://otl.moe/read/example/10.5", "publishedDate": None})

    def test_otl_dates_are_bound_to_latest_chapter_in_each_card(self):
        content = b'<div data-latest-item><time datetime="2026-10-30T08:13:00Z"></time><a href="/read/example/17">17</a><a href="/read/example/16">16</a></div><div data-latest-item><time datetime="invalid"></time><a href="/read/other/1">1</a></div>'
        self.assertEqual(otl_publication_dates(content), {"https://otl.moe/read/example/17": "2026-10-30"})

    def test_otl_date_is_kept_when_chapter_leaves_homepage(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        previous = {"url": "https://otl.moe/read/example/17", "publishedDate": "2026-10-20"}
        with patch("scripts.mangas.fetch", return_value=b'<a class="chapter-title" href="/read/example/17">17</a>'):
            result = collect_manga(manga, previous, self.now, {})
            self.assertEqual(result["publishedDate"], "2026-10-20")
            result = collect_manga(manga, previous, self.now, {previous["url"]: "2026-10-21"})
            self.assertEqual(result["publishedDate"], "2026-10-21")
        with patch("scripts.mangas.fetch", return_value=b'<a class="chapter-title" href="/read/example/18">18</a>'):
            self.assertIsNone(collect_manga(manga, previous, self.now, {})["publishedDate"])

    def test_otl_rejects_external_other_series_and_reading_button(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        for href, classes in (("https://evil.example/read/example/99", "chapter-title"), ("/read/other/99", "chapter-title"), ("/read/example/1", "button")):
            with self.subTest(href=href, classes=classes), self.assertRaises(ValueError):
                chapter_list(f'<a class="{classes}" href="{href}">Chapter 99</a>'.encode(), manga)

    def test_source_change_fetches_immediately_and_drops_old_link_on_failure(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        previous = {"pageUrl": "https://comix.ws/title/abc-example", "url": "https://otl.moe/read/example/12", "checkedAt": self.now.isoformat(), "ok": True}
        with patch("scripts.mangas.fetch", side_effect=ValueError("Indisponible")) as request:
            result = collect_manga(manga, previous, self.now)
        request.assert_called_once_with(manga["pageUrl"])
        self.assertFalse(result["ok"])
        self.assertNotIn("url", result)
        self.assertEqual(result["source"], "otl")

    def test_failed_collection_preserves_last_known_chapter(self):
        previous = {"chapter": "Chapter 12", "url": "https://otl.moe/read/example/12"}
        with patch("scripts.mangas.fetch", side_effect=ValueError("Indisponible")):
            result = collect_manga(self.manga, previous, self.now)
        self.assertFalse(result["ok"])
        self.assertEqual(result["chapter"], previous["chapter"])

    def test_otl_check_interval_and_source_change(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        previous = dict(manga, checkedAt=self.now.isoformat())
        self.assertTrue(recently_checked(manga, previous, self.now + datetime.timedelta(minutes=29)))
        self.assertFalse(recently_checked(manga, previous, self.now + datetime.timedelta(minutes=30)))
        self.assertFalse(recently_checked(manga, dict(previous, pageUrl="https://example.com/"), self.now))

    def test_recent_check_does_not_request_site(self):
        previous = {"checkedAt": self.now.isoformat(), "chapter": "Chapter 12", "ok": True}
        with patch("scripts.mangas.fetch") as request:
            result = collect_manga(self.manga, previous, self.now)
        request.assert_not_called()
        self.assertEqual(result["chapter"], "Chapter 12")

    def test_first_observation_is_stable_for_same_chapter(self):
        previous = {"url": "https://otl.moe/read/example/12", "firstSeenAt": "2026-10-23T20:00:00+00:00"}
        chapter = {"url": previous["url"], "chapter": "Chapter 12", "publishedDate": "2026-10-24"}
        with patch("scripts.mangas.fetch", return_value=b""), patch("scripts.mangas.chapter_list", return_value=[chapter]):
            result = collect_manga(self.manga, previous, self.now, {chapter["url"]: chapter["publishedDate"]})
        self.assertEqual(result["firstSeenAt"], previous["firstSeenAt"])
        self.assertEqual(result["publishedDate"], "2026-10-24")

    def test_new_chapter_has_new_observation(self):
        previous = {"url": "https://otl.moe/read/example/11", "firstSeenAt": "2026-10-20T20:00:00+00:00"}
        chapter = {"url": "https://otl.moe/read/example/12", "chapter": "Chapter 12", "publishedDate": "2026-10-25"}
        with patch("scripts.mangas.fetch", return_value=b""), patch("scripts.mangas.chapter_list", return_value=[chapter]):
            result = collect_manga(self.manga, previous, self.now, {chapter["url"]: chapter["publishedDate"]})
        self.assertEqual(result["firstSeenAt"], self.now.isoformat())
        self.assertEqual(result["publishedDate"], "2026-10-25")

    def test_same_day_publications_ignore_duplicates_and_other_dates(self):
        base = "https://otl.moe/read/example/"
        content = "".join(f'<a class="chapter-title" href="{base}{n}">Chapter {n}</a>' for n in (13, 12.5, 12.5, 12))
        dates = {base+"13": "2026-10-24", base+"12.5": "2026-10-24", base+"12": "2026-10-23"}
        with patch("scripts.mangas.fetch", return_value=content.encode()):
            result = collect_manga(self.manga, {}, self.now, dates)
        self.assertEqual(result["url"], base+"13")
        self.assertEqual(result["sameDayCount"], 2)
        self.assertEqual(len(result["recentChapters"]), 1)

    def test_undated_releases_are_tracked_across_checks_without_counting_history(self):
        manga = dict(self.manga, source="otl", pageUrl="https://otl.moe/series/example/")
        def collect(numbers, previous, now, dates=None):
            content = "".join(f'<a class="chapter-title" href="/read/example/{n}">Chapter {n}</a>' for n in numbers)
            with patch("scripts.mangas.fetch", return_value=content.encode()):
                return collect_manga(manga, previous, now, dates)

        start = self.now.replace(hour=8)
        initial = collect([9, 8, 7], {}, start)
        self.assertEqual(len(initial["recentChapters"]), 1)
        next_day = start + datetime.timedelta(days=1)
        result = collect([9, 10, 10.5, 8], initial, next_day, {
            "https://otl.moe/read/example/10.5": "2026-10-25",
        })
        self.assertEqual(result["chapter"], "Chapter 10.5")
        self.assertNotIn("sameDayCount", result)
        result = collect([11, 10.5, 10, 9, 8], result, next_day.replace(hour=10))
        recent = result["recentChapters"]
        self.assertEqual([entry["url"].rsplit("/", 1)[-1] for entry in recent], ["11", "10.5", "10", "9"])
        self.assertEqual([entry["firstSeenAt"] for entry in recent], [
            next_day.replace(hour=10).isoformat(), next_day.isoformat(), next_day.isoformat(), start.isoformat(),
        ])
        self.assertEqual(recent[1]["publishedDate"], "2026-10-25")

    def test_migration_even_when_check_is_throttled(self):
        previous = {"url": "https://otl.moe/read/example/12", "checkedAt": self.now.isoformat(), "lastSuccessAt": "2026-10-23T23:55:00+00:00"}
        with patch("scripts.mangas.fetch") as request:
            result = collect_manga(self.manga, previous, self.now)
        request.assert_not_called()
        self.assertEqual(result["firstSeenAt"], previous["lastSuccessAt"])

    def test_bd_keeps_only_latest_without_48_hour_limit(self):
        older = {"source": "bd", "title": "Old", "url": "https://example.com/old", "publishedAt": "2025-01-01T00:00:00+00:00"}
        latest = dict(older, url="https://example.com/latest", publishedAt="2026-01-01T00:00:00+00:00")
        news = dict(latest, source="tech", url="https://example.com/tech")
        result = merge_articles([older, latest, news], [], {"bd", "tech"}, self.now, {"bd"})
        self.assertEqual(result, [latest])
