import datetime
import html
import json
import os
import re
import time
from decimal import Decimal
from urllib.parse import urljoin, urlsplit

from scripts.collect import ROOT, UTC, clean_title, fetch, parse_date


BASE = "https://mangakatana.com/manga/"


def otl_publication_dates(content):
    dates = {}
    # Une carte de mises à jour associe sa date au dernier chapitre lié.
    for block in re.split(r'<div\b[^>]*\bdata-latest-item\b[^>]*>', content.decode("utf-8", "replace"))[1:]:
        date_match = re.search(r'<time\b[^>]*datetime=[\'\"]([^\'\"]+)', block)
        chapter_match = re.search(r'href=[\'\"](/read/[^/\'\"]+/\d+(?:\.\d+)?)/?[\'\"]', block)
        date = parse_date(date_match[1]) if date_match else None
        if date and chapter_match:
            dates["https://otl.moe" + chapter_match[1]] = date.date().isoformat()
    return dates


def otl_chapters(content, manga):
    series = urlsplit(manga["pageUrl"]).path.strip("/").split("/")[-1]
    candidates = []
    for attributes, label in re.findall(r"<a\b([^>]*)>(.*?)</a>", content.decode("utf-8", "replace"), re.S | re.I):
        href = re.search(r'\bhref=[\'\"]([^\'\"]+)[\'\"]', attributes)
        classes = re.search(r'\bclass=[\'\"]([^\'\"]+)[\'\"]', attributes)
        if not href or not classes or "chapter-title" not in classes[1].split():
            continue
        url = urljoin(manga["pageUrl"], html.unescape(href[1]))
        number = re.fullmatch(r"https://otl\.moe/read/" + re.escape(series) + r"/(\d+(?:\.\d+)?)/?", url)
        chapter = clean_title(label)
        if number and chapter:
            candidates.append((Decimal(number[1]), {"chapter": chapter, "url": url.rstrip("/"), "publishedDate": None}))
    return [chapter for _, chapter in sorted(candidates, key=lambda candidate: candidate[0], reverse=True)]


def mangakatana_chapters(content, manga):
    chapter_path = re.compile(re.escape(BASE + manga["slug"]) + r"/c\d+(?:\.\d+)*(?:[a-z])?")
    chapters = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", content.decode("utf-8", "replace"), re.S | re.I):
        for href, label in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', row, re.S | re.I):
            url = html.unescape(href)
            if not chapter_path.fullmatch(url):
                continue
            chapter = clean_title(label)
            if not chapter:
                continue
            date_match = re.search(r'class="update_time"[^>]*>(.*?)</div>', row, re.S)
            published = None
            if date_match:
                try:
                    published = datetime.datetime.strptime(clean_title(date_match[1]), "%b-%d-%Y").date().isoformat()
                except ValueError:
                    pass
            chapters.append({"chapter": chapter, "url": url, "publishedDate": published})
            break
    return chapters


def chapter_list(content, manga):
    parser = otl_chapters if manga.get("source") == "otl" else mangakatana_chapters
    chapters = parser(content, manga)
    if not chapters:
        raise ValueError("Aucun lien de chapitre reconnu")
    unique = {}
    for chapter in chapters:
        unique.setdefault(chapter["url"], chapter)
    return list(unique.values())


def recent_observations(chapters, previous, now):
    previous_url = previous.get("url", "").rstrip("/")
    observations = {entry["url"]: entry for entry in previous.get("recentChapters", [])}
    if previous_url and previous.get("firstSeenAt"):
        observations.setdefault(previous_url, {"url": previous_url, "firstSeenAt": previous["firstSeenAt"], "publishedDate": previous.get("publishedDate")})
    # Sans chapitre de référence dans la liste, initialiser avec le premier seul.
    listed = {chapter["url"].rstrip("/"): chapter for chapter in chapters}
    boundary = next((index for index, url in enumerate(listed) if url == previous_url), 1)
    cutoff = now - datetime.timedelta(days=2)
    recent = []
    for index, (url, chapter) in enumerate(listed.items()):
        if index < boundary:
            observations.setdefault(url, {"url": url, "firstSeenAt": now.isoformat(), "publishedDate": None})
        observation = observations.get(url)
        if observation and (parse_date(observation["firstSeenAt"]) or cutoff) > cutoff:
            recent.append(dict(observation, publishedDate=chapter["publishedDate"] or observation["publishedDate"]))
    return recent


def recently_checked(manga, previous, now):
    if previous.get("pageUrl") and previous["pageUrl"] != manga.get("pageUrl", BASE + manga["slug"]):
        return False
    checked = parse_date(previous.get("checkedAt"))
    return checked is not None and datetime.timedelta(0) <= now - checked < datetime.timedelta(minutes=30)


def collect_comix(item, previous, now):
    # La fiche contient aussi des recommandations. Ne lire que la série demandée.
    page = item["pageUrl"]
    stamp = now.isoformat()
    try:
        match = re.fullmatch(r"https://comix\.ws/title/([a-z0-9]+)-[a-z0-9-]+", page)
        if not match:
            raise ValueError("Adresse Comix invalide")
        hid = match[1]
        script = re.search(rb'<script\b[^>]*\bid="initial-data"[^>]*>(.*?)</script>', fetch(page), re.S)
        if not script:
            raise ValueError("Fiche Comix indisponible")
        key = json.dumps(["manga", "detail", hid], separators=(",", ":"))
        detail = json.loads(script[1], parse_float=Decimal)["queries"][key]
        number = str(detail["latestChapter"])
        if (detail["hid"] != hid or detail["url"] != urlsplit(page).path or not detail["hasChapters"]
                or not re.fullmatch(r"\d+(?:\.\d+)?", number)):
            raise ValueError("Chapitre Comix non reconnu")
        old = re.match(r"Chapter (\d+(?:\.\d+)?)", previous.get("chapter", ""))
        if old and Decimal(number) < Decimal(old[1]):
            raise ValueError("Chapitre Comix antérieur au dernier chapitre connu")
        same = old and Decimal(number) == Decimal(old[1])
        result = dict(previous if same else {}, **item, url=page, ok=True,
                      checkedAt=stamp, lastSuccessAt=stamp)
        result.pop("error", None)
        result.pop("checkedVia", None)
        if not same:
            result.update(chapter="Chapter " + number, publishedDate=None, firstSeenAt=stamp)
        return result
    except Exception as error:
        return dict(previous, **item, url=page, ok=False, checkedAt=stamp, error=str(error)[:180])


def collect_comix_backup(manga, previous, now):
    # Comix refuse les requêtes des runners GitHub. Garder la fiche comme lien de lecture.
    if recently_checked(manga, previous, now) and previous.get("checkedVia") == "mangakatana":
        return previous
    last = parse_date(previous.get("lastSuccessAt"))
    if previous.get("checkedVia") != "mangakatana" and last and now - last < datetime.timedelta(minutes=30):
        return previous
    original = {"slug": manga["slug"], "title": manga["title"]}
    saved = previous.get("backup", {})
    backup = collect_manga(original, saved, now)
    result = dict(previous, **manga, url=manga["pageUrl"], checkedVia="mangakatana",
                  checkedAt=backup["checkedAt"], ok=backup["ok"], backup=backup)
    if not backup["ok"]:
        result["error"] = backup["error"]
        return result
    result.pop("error", None)
    old = re.match(r"Chapter (\d+(?:\.\d+)?)", previous.get("chapter", ""))
    number = re.search(r"/c(\d+(?:\.\d+)?)", backup["url"])
    if old and (not number or Decimal(number[1]) < Decimal(old[1])):
        return result
    for field in ("chapter", "publishedDate", "firstSeenAt", "lastSuccessAt", "sameDayCount", "recentChapters"):
        if field in backup:
            result[field] = backup[field]
        else:
            result.pop(field, None)
    if old and Decimal(number[1]) == Decimal(old[1]) and previous.get("firstSeenAt"):
        result["firstSeenAt"] = previous["firstSeenAt"]
        result["publishedDate"] = backup.get("publishedDate") or previous.get("publishedDate")
    return result


def collect_manga(manga, previous, now, otl_dates=None):
    item = {"slug": manga["slug"], "title": manga["title"], "pageUrl": manga.get("pageUrl", BASE + manga["slug"]), "source": manga.get("source", "mangakatana")}
    if item["source"] == "comix":
        if recently_checked(manga, previous, now):
            return dict(previous, **item)
        return collect_comix(item, previous, now)
    previous = dict(previous)
    if previous.get("pageUrl") and previous["pageUrl"] != item["pageUrl"]:
        previous = {}
    # Migration : dernière observation réussie du chapitre déjà enregistré.
    if previous.get("url") and not previous.get("firstSeenAt") and parse_date(previous.get("lastSuccessAt")):
        previous["firstSeenAt"] = previous["lastSuccessAt"]
    if recently_checked(manga, previous, now):
        return dict(previous, **item)
    try:
        content = fetch(item["pageUrl"])
        chapters = chapter_list(content, manga)
        previous_url = previous.get("url", "").rstrip("/")
        if item["source"] == "otl":
            known_dates = {entry["url"]: entry["publishedDate"] for entry in previous.get("recentChapters", [])}
            known_dates[previous_url] = previous.get("publishedDate")
            for chapter in chapters:
                url = chapter["url"]
                chapter["publishedDate"] = (otl_dates or {}).get(url) or known_dates.get(url)
        latest = chapters[0]
        same_day_count = sum(chapter["publishedDate"] == latest["publishedDate"] for chapter in chapters) if latest["publishedDate"] else 0
        first_seen = previous.get("firstSeenAt") if previous_url == latest["url"].rstrip("/") else None
        recent = recent_observations(chapters, previous, now)
        result = dict(item, **latest, firstSeenAt=first_seen or now.isoformat(), ok=True, checkedAt=now.isoformat(), lastSuccessAt=now.isoformat())
        if same_day_count > 1:
            result["sameDayCount"] = same_day_count
        if recent:
            result["recentChapters"] = recent
        return result
    except Exception as error:
        return dict(previous, **item, ok=False, checkedAt=now.isoformat(), error=str(error)[:180])


def main():
    target = ROOT / "data" / "mangas.json"
    previous = json.loads(target.read_text()) if target.exists() else {"mangas": []}
    saved = {item["slug"]: item for item in previous["mangas"]}
    now = datetime.datetime.now(UTC)
    items = []
    selection = json.loads((ROOT / "mangas.json").read_text())
    otl_dates = {}
    if any(m.get("source") == "otl" and not recently_checked(m, saved.get(m["slug"], {}), now) for m in selection):
        try:
            otl_dates = otl_publication_dates(fetch("https://otl.moe/"))
        except Exception:
            print("Dates OTL indisponibles ; conservation des dates déjà connues.", flush=True)
        time.sleep(1)
    for manga in selection:
        previous_item = saved.get(manga["slug"], {})
        if manga.get("source") == "comix" and os.getenv("GITHUB_ACTIONS") == "true":
            item = collect_comix_backup(manga, previous_item, now)
        else:
            item = collect_manga(manga, previous_item, now, otl_dates)
        items.append(item)
        print(manga["title"] + ": " + (item.get("chapter", "Sans chapitre") if item["ok"] else item["error"]), flush=True)
        if item["checkedAt"] == now.isoformat():
            time.sleep(1)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"mangas": items}, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(target)


if __name__ == "__main__":
    main()
