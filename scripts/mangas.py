import datetime
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from decimal import Decimal
from urllib.parse import urljoin, urlsplit

from scripts.collect import FeedTree, ROOT, UTC, clean_title, fetch, parse_date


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


def chapter_list(content, manga):
    chapters = otl_chapters(content, manga)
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


def same_comix_series(first, second):
    pattern = r"https://comix\.ws/title/([a-z0-9]+)-[a-z0-9-]+"
    a, b = re.fullmatch(pattern, first), re.fullmatch(pattern, second)
    return bool(a and b and a[1] == b[1])


def recently_checked(manga, previous, now):
    if previous.get("pageUrl") and previous["pageUrl"] != manga["pageUrl"]:
        if manga["source"] != "comix" or not same_comix_series(previous["pageUrl"], manga["pageUrl"]):
            return False
    checked = parse_date(previous.get("checkedAt"))
    return checked is not None and datetime.timedelta(0) <= now - checked < datetime.timedelta(minutes=30)


def comix_result(item, previous, now, detail):
    page = item["pageUrl"]
    hid = page.rsplit("/", 1)[-1].split("-", 1)[0]
    number = str(detail["latestChapter"])
    title = detail["title"]
    if (detail["hid"] != hid or not re.fullmatch(r"/title/" + re.escape(hid) + r"-[a-z0-9-]+", detail["url"]) or not detail["hasChapters"]
            or not isinstance(title, str) or not title.strip()
            or not re.fullmatch(r"\d+(?:\.\d+)?", number) or Decimal(number) <= 0):
        raise ValueError("Fiche Comix non reconnue")
    old = re.match(r"Chapter (\d+(?:\.\d+)?)", previous.get("chapter", ""))
    stamp = now.isoformat()
    # Le titre peut changer, mais l’identifiant Comix doit rester identique.
    page = "https://comix.ws" + detail["url"]
    result = dict(item, url=page, ok=True, checkedAt=stamp, lastSuccessAt=stamp)
    result["pageUrl"] = page
    result.update(title=title.strip(), chapter="Chapter " + number, publishedDate=None)
    if old and Decimal(number) == Decimal(old[1]):
        for key in ("firstSeenAt", "publishedDate", "sameDayCount"):
            if key in previous:
                result[key] = previous[key]
    elif not old or Decimal(number) > Decimal(old[1]):
        result["firstSeenAt"] = stamp
    # Une renumérotation à la baisse ne constitue pas une sortie du jour.
    return result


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
        return comix_result(item, previous, now, detail)
    except Exception as error:
        return dict({**item, **previous}, url=page, ok=False, checkedAt=stamp,
                    httpStatus=getattr(error, "code", None), error=str(error)[:180])


def collect_manga(manga, previous, now, otl_dates=None):
    item = {"slug": manga["slug"], "title": manga["title"], "pageUrl": manga["pageUrl"], "source": manga["source"]}
    if item["source"] == "comix":
        if recently_checked(manga, previous, now):
            return dict(item, **previous)
        if same_comix_series(item["pageUrl"], previous.get("pageUrl", "")):
            item["pageUrl"] = previous["pageUrl"]
        return collect_comix(item, previous, now)
    if item["source"] != "otl":
        raise ValueError("Source de manga inconnue")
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


def release_feed(content):
    root = ET.fromstring(content, parser=ET.XMLParser(target=FeedTree()))
    releases = []
    for row in root.findall("./channel/item"):
        description = row.findtext("description") or ""
        series = re.search(r'https://www\.mangaupdates\.com/series\.html\?id=(\d+)"', description)
        chapter = re.search(r" c\.(?:\d+(?:\.\d+)?-)?(\d+(?:\.\d+)?)\s*$", row.findtext("title") or "")
        if not series or not chapter:
            continue
        try:
            day = datetime.date.fromisoformat(description[:10])
        except ValueError:
            continue
        releases.append((int(series[1]), day, chapter[1]))
    if not releases:
        raise ValueError("Flux MangaUpdates sans sortie reconnue")
    return releases


def release_watch(selection, items, previous, now):
    # Une lecture publique groupée. Les annonces restent séparées des données Comix.
    tracked = {m["muId"]: m["slug"] for m in selection if m["source"] == "comix" and "muId" in m}
    if not tracked:
        return {}
    known = {m["slug"]: m for m in items}
    watch = {"checkedAt": now.isoformat(), "lastSuccessAt": previous.get("lastSuccessAt")}
    candidates = []
    for alert in previous.get("alerts", []):
        candidates.append((alert["id"], datetime.date.fromisoformat(alert["day"]), alert["number"]))
    try:
        candidates.extend(release_feed(fetch("https://api.mangaupdates.com/v1/releases/rss")))
        watch["lastSuccessAt"] = watch["checkedAt"]
    except Exception as error:
        print(f"MangaUpdates indisponible : {error}", flush=True)
    alerts = {}
    for series, day, number in candidates:
        slug = tracked.get(series)
        if not slug or not 0 <= (now.date() - day).days < 7:
            continue
        current = re.fullmatch(r"Chapter (\d+(?:\.\d+)?)", known[slug].get("chapter", ""))
        if current and Decimal(number) <= Decimal(current[1]):
            continue
        if slug not in alerts or Decimal(number) > Decimal(alerts[slug]["number"]):
            alerts[slug] = dict(id=series, slug=slug, day=day.isoformat(), number=number)
    watch["alerts"] = sorted(alerts.values(), key=lambda a: a["day"], reverse=True)
    return watch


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
    blocked = False
    for manga in selection:
        previous_item = saved.get(manga["slug"], {})
        requested = not recently_checked(manga, previous_item, now)
        if manga["source"] == "comix" and requested and blocked:
            item = dict({**manga, **previous_item}, ok=False, checkedAt=now.isoformat(),
                        error="Vérification suspendue après un refus de Comix")
            requested = False
        else:
            item = collect_manga(manga, previous_item, now, otl_dates)
            if manga["source"] == "comix" and requested and item.get("httpStatus") in (403, 429):
                blocked = True
        items.append(item)
        print(manga["title"] + ": " + (item.get("chapter", "Sans chapitre") if item["ok"] else item["error"]), flush=True)
        if requested:
            time.sleep(1)
    watch = release_watch(selection, items, previous.get("releaseWatch", {}), now)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"mangas": items, "releaseWatch": watch}, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(target)


if __name__ == "__main__":
    main()
