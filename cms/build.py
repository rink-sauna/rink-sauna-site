"""Build the public Pages directory from the static site and published microCMS stories."""
import datetime as dt
import html
import json
import os
from pathlib import Path
import re
import shutil
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads(Path(__file__).with_name("stories.json").read_text("utf-8"))
CHOICES = {f["fieldId"]: [i["value"] for i in f["selectItems"]]
           for f in SCHEMA["apiFields"] if "selectItems" in f}
AUDIENCES = {"施設・事業": "business", "ご自宅・別荘": "private"}
PUBLIC_FIELDS = ("id,publishedAt,approved,title,lead,audience,area,model,heater,background,"
                 "installation,voice,cover,coverAlt,gallery,captions")
JST = dt.timezone(dt.timedelta(hours=9))
esc = html.escape


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_published(service, key, opener=None):
    """Only the public list API. Never request unpublished content or a draft key."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", service) or not key.strip():
        raise ValueError("Set MICROCMS_SERVICE_ID and the read-only MICROCMS_READ_KEY")
    opener = opener or urllib.request.build_opener(NoRedirect())
    items = []
    total = None
    while total is None or len(items) < total:
        query = urllib.parse.urlencode(dict(limit=50, offset=len(items), orders="-publishedAt,-createdAt", fields=PUBLIC_FIELDS))
        url = f"https://{service}.microcms.io/api/v1/stories?{query}"
        req = urllib.request.Request(url, headers={"X-MICROCMS-API-KEY": key})
        with opener.open(req, timeout=30) as response:
            page = json.load(response)
        if total is None:
            total = page["totalCount"]
        batch = page["contents"]
        if (type(total) is not int or total < 0 or total != page["totalCount"]
                or page["offset"] != len(items) or not isinstance(batch, list)
                or (not batch and len(items) < total) or len(items) + len(batch) > total):
            raise ValueError("Inconsistent microCMS pagination. Retry after publishing finishes.")
        items.extend(batch)
    if len(set(x["id"] for x in items)) != len(items):
        raise ValueError("Duplicate IDs in response")
    return items


def only(value, values):
    if not isinstance(value, list) or len(value) != 1 or value[0] not in values:
        raise ValueError("Check the audience or area selection")
    return value[0]


def photo(media, alt, width, cover=False):
    url = urllib.parse.urlsplit(media["url"])
    if (url.scheme != "https" or url.netloc != "images.microcms-assets.io"
            or not url.path.startswith("/assets/") or url.fragment):
        raise ValueError("Please select an image uploaded to microCMS")
    src = urllib.parse.urlunsplit((url.scheme, url.netloc, url.path, f"w={width}&auto=format", ""))
    w, h = int(media["width"]), int(media["height"])
    if min(w, h) < 1:
        raise ValueError("Invalid image dimensions")
    attrs = 'class="article-cover__image" fetchpriority="high"' if cover else 'class="article-image" loading="lazy"'
    return (f'<img src="{esc(src)}" width="{w}" height="{h}" alt="{esc(alt)}" '
            f'{attrs} decoding="async">')


def single_replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Static template changed. Check the stories page before publishing.")
    return text.replace(old, new, 1)


def render(row, shell, date):
    # Keep the same global navigation, layout and contact links as static stories.
    slug = row["id"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", slug):
        raise ValueError("Unexpected content ID")
    title, lead = row["title"].strip(), row["lead"].strip()
    if not title or not lead or not row.get("cover"):
        raise ValueError("A published story needs a title, lead and cover image")
    audience_label = only(row["audience"], AUDIENCES)
    audience = AUDIENCES[audience_label]
    region = only(row["area"], CHOICES["area"])
    area = "" if region == "非公開" else region
    group_url = f"../../stories/index.html?audience={audience}#case-studies"
    path = f"news/cms-{slug}/index.html"
    alt = row.get("coverAlt") or title
    preview = photo(row["cover"], alt, 800)
    caption = " ／ ".join(filter(None, [area, audience_label]))
    card = (f'<article class="installation-card"><a href="../{path}"><figure>{preview}</figure>'
            f'<div class="installation-caption"><p>{esc(caption)}</p><h3>{esc(title)}</h3></div></a></article>')
    facts = [("導入区分", audience_label), ("設置場所", area), ("導入モデル", row.get("model")),
             ("熱源", row.get("heater"))]
    table = "".join(f'<tr><th scope="row">{label}</th><td>{esc(v)}</td></tr>' for label, v in facts if v)
    sections = [("導入概要", '<div class="table-wrap article-table-wrap" role="region" aria-label="導入概要" '
                 f'tabindex="0"><table class="data-table"><tbody>{table}</tbody></table></div>')]
    def paragraphs(s):
        return "".join(f"<p>{esc(line.strip())}</p>" for line in s.splitlines() if line.strip())
    for field, name in [("background", "導入のきっかけ"), ("installation", "設置の工夫"), ("voice", "お客様の声")]:
        if row.get(field):
            sections.append((name, paragraphs(row[field])))
    gallery = row.get("gallery") or []
    labels = (row.get("captions") or "").splitlines()
    if labels and len(labels) != len(gallery):
        raise ValueError("Match photo captions to the number of gallery images")
    if gallery:
        figures = []
        for n, image in enumerate(gallery):
            label = labels[n].strip() if labels else ""
            pic = photo(image, label or f"{title} 設置写真{n+1}", 1440)
            note = f"<figcaption>{esc(label)}</figcaption>" if label else ""
            figures.append(f"<figure>{pic}{note}</figure>")
        sections.append(("設置の様子", "".join(figures)))
    toc = "".join(f'<li class="toc-level-2"><a href="#article-section-{i}">{name}</a></li>'
                  for i, (name, _) in enumerate(sections, 1))
    body = paragraphs(lead) + "".join(f'<h2 id="article-section-{i}">{name}</h2>{value}'
                                      for i, (name, value) in enumerate(sections, 1))
    prefix, source_main = shell.split('<main id="main">')
    page_title = esc(title) + "｜Rink SAUNA"
    for start, end, value in [("<title>", "</title>", page_title),
                              ('<meta name="description" content="', '">', esc(lead)),
                              ('<meta property="og:title" content="', '">', page_title),
                              ('<meta property="og:description" content="', '">', esc(lead))]:
        head, tail = prefix.split(start)
        prefix = head + start + value + end + tail.split(end, 1)[1]
    aside = source_main[source_main.index('<div class="article-aside-cta">'):source_main.index("</aside>")]
    bottom = source_main[source_main.index('<section class="cta-band consultation-band">'):]
    cover = photo(row["cover"], alt, 1800, True)
    page = f'''{prefix}<main id="main">
<nav class="pathway" aria-label="パンくずリスト"><div class="container"><span class="pathway-label" aria-hidden="true">現在地</span>
<ol><li><a href="../../index.html">トップ</a></li><li><a href="../../stories/index.html">導入事例</a></li>
<li><a href="{group_url}">{esc(audience_label)}</a></li><li aria-current="page">{esc(title)}</li></ol></div></nav>
<article class="article-page"><header class="article-header container"><div class="article-top-meta">
<a class="editorial-label" href="../../stories/index.html">Rink導入事例</a>
<div><time datetime="{date.isoformat()}">公開 {date:%Y.%m.%d}</time></div></div>
<h1>{esc(title)}</h1><p class="article-location">{esc(caption)}</p></header>
<figure class="article-cover">{cover}</figure><div class="container article-reading-layout">
<div class="article-reading-main"><details class="article-toc-mobile"><summary>この記事の目次 <span aria-hidden="true">＋</span></summary><ol>{toc}</ol></details>
<div class="article-body">{body}</div><div class="article-back"><a class="text-link" href="{group_url}">← 導入事例一覧へ</a>
<button type="button" class="text-link article-copy" data-copy-link>記事のリンクをコピー <span aria-hidden="true">＋</span></button>
<p class="article-copy-status" role="status" data-copy-status></p></div></div>
<aside class="article-reading-aside"><div class="article-aside-inner"><div class="article-toc"><p class="eyebrow">CONTENTS</p>
<h2>この記事の目次</h2><ol>{toc}</ol></div>{aside}</aside></div></article>{bottom}'''
    search = " ".join(filter(None, [title, caption, lead, row.get("model"), row.get("heater"),
                                    row.get("background"), row.get("installation"), row.get("voice"), *labels]))
    entry = dict(id="cms-"+slug, kind="rink_case", audience=audience, area=area or "unknown",
                 title=title, search=search, url="../"+path, html=card)
    return entry, path, page


def build(output, rows):
    # Each run starts from the checked-in files. Unpublished CMS pages disappear on the next deploy.
    if output.exists():
        raise FileExistsError("Use a new directory for every build")
    output.mkdir(parents=True)
    for item in ("index.html", "Rink-SAUNA.html", "開き方.txt", "CNAME"):
        if (ROOT / item).is_file():
            shutil.copyfile(ROOT / item, output / item)
    site = output / "site"
    shutil.copytree(ROOT / "site", site)
    listing = site / "stories/index.html"
    source = listing.read_text("utf-8")
    template = (site / "news/1901/index.html").read_text("utf-8")
    records = []
    for row in rows:
        if not row.get("publishedAt") or row.get("approved") is not True:
            continue
        published = dt.datetime.fromisoformat(row["publishedAt"].replace("Z", "+00:00"))
        if published > dt.datetime.now(JST):
            continue
        record, path, page = render(row, template, published.astimezone(JST).date())
        target = site / path
        target.parent.mkdir(exist_ok=False)
        target.write_text(page, encoding="utf-8")
        records.append(record)
    if not records:
        return 0
    tag = '<script type="application/json" id="stories-data">'
    _, tail = source.split(tag)
    raw = tail.split("</script>", 1)[0]
    archive = json.loads(raw)
    limit = int(re.search(r'data-source="stories-data" data-limit="(\d+)"', source)[1])
    cards = lambda data: "".join(r["html"] for r in data[:limit])
    grid = '<div class="editorial-grid" data-results-grid>'
    combined = records + archive
    source = single_replace(source, grid + cards(archive) + '</div>', grid + cards(combined) + '</div>')
    safe = json.dumps(combined, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    source = single_replace(source, tag + raw + "</script>", tag + safe + "</script>")
    areas = {r["area"] for r in combined}
    options = ''.join(f'<option value="{esc(v)}">{esc(v)}</option>'
                      for v in CHOICES["area"] if v in areas and v != "非公開")
    start = '<select data-filter-area><option value="all">すべてのエリア</option>'
    stop = '<option value="unknown">'
    before, tail = source.split(start)
    _, last = tail.split(stop, 1)
    listing.write_text(before + start + options + stop + last, encoding="utf-8")
    return len(records)


if __name__ == "__main__":
    data = fetch_published(os.environ["MICROCMS_SERVICE_ID"], os.environ["MICROCMS_READ_KEY"])
    print("CMS stories included:", build(ROOT / "_site", data))
