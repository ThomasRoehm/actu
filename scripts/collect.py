import concurrent.futures
import datetime
import email.utils
import html
import itertools
import json
import pathlib
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


ROOT = pathlib.Path(__file__).resolve().parents[1]
UTC = datetime.timezone.utc
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/rss+xml, application/atom+xml, text/html, */*"}


class FeedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        # MacGeneration héberge son flux sur un domaine distinct.
        origin = urllib.parse.urlsplit(req.full_url).netloc
        allowed = {origin}
        if origin == "rss.macg.co":
            allowed.add("cdn.mgig.fr")
        if target.scheme != "https" or target.netloc not in allowed:
            raise ValueError("Redirection de collecte refusée")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, *, headers=HEADERS):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("Collecte HTTPS uniquement")
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.build_opener(FeedRedirect).open(request, timeout=35) as response:
        content = response.read(8_000_001)
        if len(content) > 8_000_000:
            raise ValueError("Réponse trop volumineuse")
        return content


def parse_date(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        date = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            date = email.utils.parsedate_to_datetime(value)
        except (ValueError, TypeError, IndexError):
            return None
    if date.tzinfo is None:
        return None
    try:
        return date.astimezone(UTC)
    except OverflowError:
        return None


def clean_title(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", str(value or ""))).split())


def canonical_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urllib.parse.urlsplit(html.unescape(value))
        if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
            return None
        parsed.port  # Vérifier aussi les ports malformés sans interrompre tout le flux.
    except ValueError:
        return None
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = [(key, item) for key, item in query if not key.startswith("utm_") and key not in ("fbclid", "gclid")]
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), ""))


def article(source, title, url, published):
    date = parse_date(published)
    url = canonical_url(url)
    title = clean_title(title)
    if not date or not url or not title:
        return None
    return {"source": source["id"], "title": title, "url": url, "publishedAt": date.isoformat()}


class FeedTree(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ValueError("Déclaration DTD interdite dans un flux")


def parse_feed(content, source):
    root = ET.fromstring(content, parser=ET.XMLParser(target=FeedTree()))
    entries = root.findall(".//item") + root.findall("{http://www.w3.org/2005/Atom}entry")
    if not entries:
        raise ValueError("Flux sans entrée reconnue")
    result = []
    for entry in entries:
        fields = {}
        for child in entry:
            tag = child.tag.split("}")[-1]
            if tag == "link" and child.attrib.get("href"):
                if child.attrib.get("rel", "alternate") == "alternate":
                    fields["link"] = child.attrib["href"]
            elif child.text:
                fields.setdefault(tag, child.text)
        item = article(source, fields.get("title"), fields.get("link"), fields.get("pubDate") or fields.get("published") or fields.get("date") or fields.get("updated"))
        if item:
            result.append(item)
    if not result:
        raise ValueError("Aucune entrée avec date et lien valides")
    return result


def collect_source(source):
    try:
        return source, parse_feed(fetch(source["feed"]), source), None
    except Exception as error:
        return source, [], str(error)[:180]


def merge_articles(previous, incoming, source_ids, now, latest_source_ids=()):
    cutoff = now - datetime.timedelta(hours=48)
    merged = {}
    for item in itertools.chain(previous, incoming):
        source = item.get("source")
        if source not in source_ids:
            continue
        date = parse_date(item.get("publishedAt"))
        if not date or date > now or (date < cutoff and source not in latest_source_ids):
            continue
        url = canonical_url(item.get("url"))
        # À date égale, garder les éventuelles corrections du nouveau flux.
        if url and (url not in merged or date >= merged[url][0]):
            merged[url] = (date, dict(item, url=url))
    result = []
    seen = set()
    for _, item in sorted(merged.values(), key=lambda pair: pair[0], reverse=True):
        if item["source"] in latest_source_ids:
            if item["source"] in seen:
                continue
            seen.add(item["source"])
        result.append(item)
    return result


def main():
    sources = json.loads((ROOT / "sources.json").read_text())
    target = ROOT / "data" / "articles.json"
    previous = json.loads(target.read_text()) if target.exists() else {"articles": [], "sources": []}
    previous_status = {source["id"]: source for source in previous.get("sources", [])}
    now = datetime.datetime.now(UTC)
    incoming, statuses = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for source, items, error in pool.map(collect_source, sources):
            incoming.extend(items)
            status = {key: source[key] for key in ("id", "name", "url", "group")}
            status["language"] = source.get("language", "fr")
            extension = "jpg" if (ROOT / "icons" / (source["id"] + ".jpg")).exists() else "png"
            status["icon"] = "icons/" + source["id"] + "." + extension
            status.update(ok=error is None, error=error, lastSuccessAt=now.isoformat() if error is None else previous_status.get(source["id"], {}).get("lastSuccessAt"))
            statuses.append(status)
            print(f'{source["name"]}: {error or str(len(items)) + " articles lus"}', flush=True)
    if not any(source["ok"] for source in statuses):
        raise RuntimeError("Toutes les collectes ont échoué ; publication annulée")
    articles = merge_articles(previous.get("articles", []), incoming, {source["id"] for source in sources}, now, {source["id"] for source in sources if source["group"] == "BD"})
    target.parent.mkdir(exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"generatedAt": now.isoformat(), "sources": statuses, "articles": articles}, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(target)
    print(f"{len(articles)} articles conservés : 48 heures hors BD, dernière publication par source BD.")


if __name__ == "__main__":
    main()
