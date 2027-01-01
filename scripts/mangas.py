import datetime
import html
import json
import re
import time
from decimal import Decimal
from urllib.parse import urljoin, urlsplit

from scripts.collect import ROOT, UTC, clean_title, fetch, parse_date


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


def collect_mangadex(item, previous, now):
    stamp = now.isoformat()
    page = item["pageUrl"]
    try:
        series = re.fullmatch(r"https://mangadex\.org/title/([a-f0-9-]{36})", page)
        if not series:
            raise ValueError("Fiche MangaDex invalide")
        url = (f"https://api.mangadex.org/manga/{series[1]}/feed?translatedLanguage%5B%5D=en"
               "&order%5Bchapter%5D=desc&limit=10&includeExternalUrl=0")
        response = json.loads(fetch(url, headers={"User-Agent": "Actu/1.0 (+https://thomasroehm.github.io/actu/)"}))
        candidates = []
        for row in response["data"]:
            chapter = row["attributes"]
            number = chapter.get("chapter") or ""
            date = parse_date(chapter.get("readableAt") or chapter.get("publishAt"))
            if (chapter.get("translatedLanguage") == "en" and not chapter.get("externalUrl")
                    and not chapter.get("isUnavailable") and chapter.get("pages", 0) > 0
                    and re.fullmatch(r"\d+(?:\.\d+)?", number) and date and date <= now
                    and re.fullmatch(r"[a-f0-9-]{36}", row["id"])):
                candidates.append((Decimal(number), date, row["id"]))
        if not candidates:
            raise ValueError("Aucun chapitre anglais hébergé sur MangaDex")
        number, date, _ = max(candidates)
        old = re.fullmatch(r"Chapter (\d+(?:\.\d+)?)", previous.get("chapter", ""))
        if old and number < Decimal(old[1]):
            raise ValueError("Chapitre MangaDex antérieur au dernier numéro connu")
        return dict(item, chapter=f"Chapter {number}", url=page, ok=True, checkedAt=stamp,
                    lastSuccessAt=stamp, publishedDate=date.date().isoformat(),
                    firstSeenAt=previous.get("firstSeenAt", stamp) if old and number == Decimal(old[1]) else stamp)
    except Exception as error:
        return dict({**item, **previous}, ok=False, checkedAt=stamp,
                    httpStatus=getattr(error, "code", None), error=str(error)[:180])


def collect_manga(manga, previous, now, otl_dates=None):
    item = {"slug": manga["slug"], "title": manga["title"], "pageUrl": manga["pageUrl"], "source": manga["source"]}
    if item["source"] == "mangadex":
        return previous if recently_checked(manga, previous, now) else collect_mangadex(item, previous, now)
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


def mangabaka_totals(ids):
    # L’API v2 accepte 50 identifiants par requête et peut omettre les fiches inactives.
    totals = {}
    for start in range(0, len(ids), 50):
        if start:
            time.sleep(1)
        batch = ids[start:start + 50]
        query = "&".join(f"id={series}" for series in batch)
        response = json.loads(fetch("https://api.mangabaka.org/v2/series/batch?" + query,
                                    headers={"Accept": "application/json",
                                             "User-Agent": "Actu/1.0 (+https://thomasroehm.github.io/actu/)"}))
        if response["status"] != 200 or not isinstance(response["data"], list):
            raise ValueError("Réponse MangaBaka invalide")
        for row in response["data"]:
            number = str(row.get("total_chapters"))
            if (row["id"] in batch and row.get("state") == "active"
                    and re.fullmatch(r"\d+(?:\.\d+)?", number) and Decimal(number) > 0):
                totals[str(row["id"])] = number
    return totals


def release_watch(selection, items, previous, now):
    tracked = {m["mangaBakaId"]: m["slug"] for m in selection
               if m["source"] == "comix" and "mangaBakaId" in m}
    if not tracked:
        return {}
    if previous.get("source") != "mangabaka":
        previous = {}
    checked = parse_date(previous.get("checkedAt"))
    watch = dict(previous, source="mangabaka", alerts=[])
    if not checked or not datetime.timedelta(0) <= now - checked < datetime.timedelta(minutes=30):
        watch["checkedAt"] = now.isoformat()
        try:
            totals = mangabaka_totals(list(tracked))
            watch["totals"] = {**previous.get("totals", {}), **totals}
            if len(totals) != len(tracked):
                raise ValueError(f"{len(totals)}/{len(tracked)} totaux disponibles")
            watch["lastSuccessAt"] = watch["checkedAt"]
        except Exception as error:
            print(f"MangaBaka indisponible : {error}", flush=True)

    # Un total de catalogue ne garantit ni la numérotation ni la disponibilité sur Comix.
    known = {m["slug"]: m for m in items}
    for series, slug in tracked.items():
        number = watch.get("totals", {}).get(str(series))
        current = re.fullmatch(r"Chapter (\d+(?:\.\d+)?)", known[slug].get("chapter", ""))
        if number and current and Decimal(number) > Decimal(current[1]):
            watch["alerts"].append(dict(id=series, slug=slug, number=number))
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
    blocked = set()
    for manga in selection:
        previous_item = saved.get(manga["slug"], {})
        requested = not recently_checked(manga, previous_item, now)
        if requested and manga["source"] in blocked:
            item = dict({**manga, **previous_item}, ok=False, checkedAt=now.isoformat(),
                        error="Vérification suspendue après un refus de la source")
            requested = False
        else:
            item = collect_manga(manga, previous_item, now, otl_dates)
            if requested and item.get("httpStatus") in (403, 429):
                blocked.add(manga["source"])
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
