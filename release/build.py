"""site/ から、ロリポップに置く公開用のファイル一式を作る。

    python release/build.py --stage live --out _public

site/ は書き換えない。検索の設定・旧URLの転送・フォームの送信・計測タグはここで足す。
リンク切れなどがあれば理由を表示して止まるので、おかしな状態のまま公開されることはない。
"""
import argparse
import csv
from html import escape, unescape
from html.parser import HTMLParser
import json
import os
import posixpath
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import quote, unquote, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
CONF = json.loads((HERE / "config.json").read_text("utf-8"))
ORIGIN = CONF["origin"]


def one(pattern, text, what):
    found = re.findall(pattern, text, re.S)
    if len(found) != 1:
        raise ValueError(f"{what}が{len(found)}か所あります（1か所のはず）")
    return found[0]


def swap(old, new, text):
    if text.count(old) != 1:
        raise ValueError(f"置き換える場所が{text.count(old)}か所あります（1か所のはず）: {old}")
    return text.replace(old, new)


def plain(fragment):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def folder_of(page):
    """news/1/index.html → /news/1"""
    return posixpath.normpath("/" + posixpath.dirname(page))


def path_of(page):
    """news/1/index.html → news/1/"""
    return page[:-len("index.html")] if posixpath.basename(page) == "index.html" else page


# ---- 旧サイトのURL

def read_old_urls():
    with open(HERE / "old-urls.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    redirects = {r["old"]: r["new"] for r in rows if r["old"] != r["new"]}
    # コラムは site/ では番号のフォルダ。旧サイトと同じ名前のフォルダにして公開する
    moved = {r["site"].rstrip("/"): r["new"].rstrip("/") for r in rows if r["site"] != r["new"]}
    return rows, redirects, moved


# ---- ページの書き換え

INDEX_LINK = re.compile(r"""(?<=["'=])((?:\.\./)*(?:[\w%.-]+/)*)index\.html(?=["'#?\\])""")


def tidy_links(text, page, moved):
    """../../column/1484/index.html → ../../column/accommodations-outdoorsauna/"""
    here = folder_of(page)
    there = moved.get(here, here)

    def shorter(match):
        target = posixpath.normpath(posixpath.join(here, match[1]))
        link = posixpath.relpath(moved.get(target, target), there)
        return "./" if link == "." else link + "/"

    return INDEX_LINK.sub(shorter, text)


def set_text(text, title, description=None):
    values = [(r"<title>(.*?)</title>", title), (r'<meta property="og:title" content="([^"]*)">', title)]
    if description:
        values += [(r'<meta name="description" content="([^"]*)">', description),
                   (r'<meta property="og:description" content="([^"]*)">', description)]
    for pattern, value in values:
        one(pattern, text, pattern)
        text = re.sub(pattern, lambda m: m[0].replace(m[1], escape(value)), text, count=1, flags=re.S)
    return text


def article_links(page, name, title, kind=None, here=None):
    """一覧ページのデータから、畳んだ文字リンクの一覧を作る。「もっと見る」を押さなくても、検索エンジンが全部の記事へたどれる。"""
    data = json.loads(one(rf'<script type="application/json" id="{name}">(.*?)</script>', page, "記事の一覧データ"))
    rows = [(re.search(r'href="([^"]+)"', item["html"])[1], plain(one(r"<h[23][^>]*>(.*?)</h[23]>", item["html"], "記事の題名")))
            for item in data if kind in (None, item["kind"])]
    if here:
        rows = [("../" + url, text) for url, text in rows if not url.endswith("/" + here)]
    items = "".join(f'<li><a href="{url}">{escape(text)}</a></li>' for url, text in rows)
    return f'<details class="article-index"><summary>{title}</summary><ul>{items}</ul></details>'


def column_index(news):
    """旧サイトにあった /column/ の一覧を、お知らせ一覧のデータから作る。"""
    data = json.loads(one(r'<script type="application/json" id="journal-data">(.*?)</script>', news, "読みものの一覧データ"))
    cards = [item["html"] for item in data if item["kind"] == "column"]
    head, rest = news.split('<main id="main">')
    main, foot = rest.split("</main>")
    consult = main[main.index('<section class="cta-band'):]
    heading = escape(CONF["column"]["heading"])
    return (set_text(head, CONF["column"]["title"], CONF["column"]["description"]) + '<main id="main">'
            '<nav class="pathway" aria-label="パンくずリスト"><div class="container">'
            '<span class="pathway-label" aria-hidden="true">現在地</span><ol><li><a href="../index.html">トップ</a></li>'
            '<li aria-current="page" title="コラム">コラム</li></ol></div></nav>'
            '<section class="section editorial-index"><div class="container"><div class="editorial-index-heading"><div>'
            f'<p class="eyebrow" lang="en">COLUMN</p><h1>{heading}</h1></div>'
            f'<p class="editorial-count"><strong>{len(cards)}</strong><span>ARTICLES</span></p></div>'
            f'<div class="editorial-grid">{"".join(cards)}</div></div></section>' + consult + "</main>" + foot)


def main_image(text, url):
    """ページの代表画像。本文で最初に出てくる大きな写真を使う。"""
    body = text[text.find("<main"):].split("</main>")[0].split("article-related")[0]
    for tag in re.findall(r"<img\b[^>]*>", body):
        src, width = re.search(r'\ssrc="([^"]+)"', tag), re.search(r'\swidth="(\d+)"', tag)
        if src and width and int(width[1]) >= 600 and not src[1].endswith(".svg"):
            return urljoin(url, unescape(src[1]))
    return f"{ORIGIN}/{CONF['default_image']}"


def structured_data(text, url, title, description, image):
    org, site = f"{ORIGIN}/#organization", f"{ORIGIN}/#website"
    page = {"@type": "WebPage", "@id": url, "url": url, "name": title, "description": description,
            "isPartOf": {"@id": site}, "primaryImageOfPage": {"@type": "ImageObject", "url": image}, "inLanguage": "ja"}
    graph = [page,
             {"@type": "WebSite", "@id": site, "url": f"{ORIGIN}/", "name": CONF["site_name"],
              "alternateName": CONF["site_alternate_names"], "publisher": {"@id": org}, "inLanguage": "ja"},
             {"@type": "Organization", "@id": org, "url": f"{ORIGIN}/", **CONF["organization"]}]
    trail = re.search(r'<nav class="pathway".*?<ol>(.*?)</ol>', text, re.S)
    if trail:
        items = []
        for n, li in enumerate(re.findall(r"<li\b.*?</li>", trail[1], re.S), 1):
            link = re.search(r'<a href="([^"]+)"', li)
            item = {"@type": "ListItem", "position": n, "name": plain(li)}
            if link:
                item["item"] = urljoin(url, unescape(link[1])).split("#")[0]
            items.append(item)
        graph.append({"@type": "BreadcrumbList", "@id": url + "#breadcrumb", "itemListElement": items})
        page["breadcrumb"] = {"@id": url + "#breadcrumb"}
    published, modified = article_dates(text)
    if published:
        graph.append({"@type": "Article", "headline": plain(one(r"<h1[^>]*>(.*?)</h1>", text, "記事の見出し")),
                      "datePublished": published, "dateModified": modified, "image": image,
                      "mainEntityOfPage": {"@id": url}, "author": {"@id": org}, "publisher": {"@id": org}, "inLanguage": "ja"})
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def article_dates(text):
    header = re.search(r'<header class="article-header.*?<h1', text, re.S)
    if not header:
        return None, None
    published = one(r'<time datetime="(\d{4}-\d\d-\d\d)"', header[0], '公開日（datetime="2026-01-05" の形）')
    modified = re.search(r"更新 (\d{4})\.(\d\d)\.(\d\d)<", header[0])
    if "更新" in header[0] and not modified:
        raise ValueError("更新日は「更新 2026.01.05」の形で書いてください")
    return published, "-".join(modified.groups()) if modified else published


def for_search(text, url):
    """検索エンジンと、URLが共有されたときの表示のための設定。"""
    title = unescape(one(r"<title>(.*?)</title>", text, "題名"))
    description = unescape(one(r'<meta name="description" content="([^"]*)">', text, "説明文"))
    image = main_image(text, url)
    text = re.sub(r'<meta name="robots"[^>]*>', "", text)
    extra = ('<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1">'
             f'<link rel="canonical" href="{escape(url)}"><meta property="og:url" content="{escape(url)}">'
             f'<meta property="og:locale" content="ja_JP"><meta property="og:image" content="{escape(image)}">'
             f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:site" content="{CONF["x_account"]}">'
             f'<script type="application/ld+json">{structured_data(text, url, title, description, image)}</script>')
    return text.replace("</head>", extra + "</head>", 1)


def with_tags(text):
    """計測タグ。今のサイトと同じGTM、GA4、Google広告。"""
    gtag = "".join(f"gtag('config','{i}');" for i in CONF["gtag"])
    tags = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={CONF["gtag"][0]}"></script>'
            "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
            f"gtag('js',new Date());{gtag}</script>"
            "<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':new Date().getTime(),event:'gtm.js'});"
            "var f=d.getElementsByTagName(s)[0],j=d.createElement(s);j.async=true;"
            "j.src='https://www.googletagmanager.com/gtm.js?id='+i;f.parentNode.insertBefore(j,f);"
            f"}})(window,document,'script','dataLayer','{CONF['gtm']}');</script>")
    viewport = re.search(r'<meta name="viewport"[^>]*>', text)
    text = text[:viewport.end()] + tags + text[viewport.end():]
    frame = (f'<noscript><iframe src="https://www.googletagmanager.com/ns.html?id={CONF["gtm"]}" height="0" width="0" '
             'style="display:none;visibility:hidden"></iframe></noscript>')
    return re.sub(r"<body[^>]*>", lambda m: m[0] + frame, text, count=1)


def with_estimate_events(text, page):
    """見積もりの使われ方をGA4に記録する部品。宛先は、config.json の gtag の1つ目（ふだん見ているGA4）だけ。"""
    script = (f'<script src="{posixpath.relpath("/assets/estimate-live.js", folder_of(page))}" '
              f'data-ga4="{CONF["gtag"][0]}" defer></script>')
    return text.replace("</head>", script + "</head>", 1)


TRACKING = "gclid yclid fclid utm_source utm_medium utm_campaign ga4_client_id referrer landing_page".split()


def with_form(text, page):
    """フォームを実際に送る設定にする。流入元の欄は、今のサイトと同じ名前にしておくとGTMが書き込む。"""
    text = text.replace('data-delivery="preview"', 'data-delivery="live"')
    hidden = "".join(f'<input type="hidden" name="{name}" data-inquiry-extra>' for name in TRACKING)
    note = ('<p class="inquiry-file-note">このサイトはreCAPTCHAで保護されています。</p>'
            "<style>.grecaptcha-badge{visibility:hidden}</style>")
    start = text.index("data-inquiry-form ")
    end = text.index("</form>", start)
    form = text[start:end]
    form = form.replace(">", ">" + hidden, 1)
    button = re.search(r"<button[^>]*data-inquiry-submit.*?</button>", form, re.S)
    form = form[:button.end()] + note + form[button.end():]
    script = (f'<script src="{posixpath.relpath("/assets/inquiry-live.js", folder_of(page))}" '
              f'data-site-key="{CONF["recaptcha_site_key"]}" defer></script>')
    text = text[:start] + form + text[end:]
    return text.replace("</head>", script + "</head>", 1)


def absolute_links(text, base):
    """404ページはどのURLでも表示されるので、相対リンクを先頭からの書き方に直す。"""
    return re.sub(r'(\s(?:href|src)=")(?![a-z]+:|[/#])(?:\./)?([^"]*")', lambda m: m[1] + base + m[2], text)


# ---- 一緒に置くファイル

def htaccess(redirects, base, live):
    home = ORIGIN + base
    lines = ["# release/build.py が作るファイル。ここを直接直しても、次の公開で上書きされる", "",
             "DirectoryIndex index.html", f"ErrorDocument 404 {base}404.html", "",
             "<IfModule mod_rewrite.c>", "RewriteEngine On", "",
             "# 旧サイトのURLから新しいURLへ。1回で着くよう、行き先は完全なURLで書く"]
    for old, new in redirects.items():
        old = old.strip("/")
        pattern = re.sub(r"([.^$*+?()\[\]{}|\\])", r"\\\1", old)
        if not old.isascii():
            pattern = f"(?:{pattern}|{quote(old)})"     # サーバーによって、変換前の形で届く場合に備える
        lines.append(f"RewriteRule ^{pattern}/?$ {home}{quote(new[1:])} [R={CONF['redirect_status']},NC,L]")
    host = re.escape(urlsplit(ORIGIN).hostname).replace(r"\-", "-")
    lines += ["", "# http:// と www. を https://rink-sauna.com にそろえる",
              "RewriteCond %{HTTPS} off [OR]", f"RewriteCond %{{HTTP_HOST}} !^{host}$ [NC]",
              f"RewriteRule ^(.*)$ {home}$1 [R=301,L]", "",
              "# /products/index.html は /products/ へ",
              r"RewriteCond %{THE_REQUEST} \s/+([^?\s]*/)?index\.html[?\s]",
              rf"RewriteRule ^(.*/)?index\.html$ {home}$1 [R=301,L]",
              "</IfModule>", "",
              "# 送信してすぐに画面を閉じても、受付を最後まで動かす（ロリポップのサーバー用。今のWordPressと同じ設定）",
              "<IfModule Litespeed>", "SetEnv noabort 1", "</IfModule>", "",
              "# ページ・CSS・JavaScriptは毎回更新を確かめ、画像や動画は1週間使い回す", "<IfModule mod_headers.c>",
              r'<FilesMatch "\.(html|css|js|json|xml|txt)$">', 'Header set Cache-Control "no-cache"', "</FilesMatch>",
              r'<FilesMatch "\.(webp|png|jpe?g|svg|ico|woff2|mp4|pdf)$">', 'Header set Cache-Control "public, max-age=604800"', "</FilesMatch>"]
    if not live:
        lines.append('Header set X-Robots-Tag "noindex, nofollow"')
    return "\n".join(lines + ["</IfModule>", ""])


def sitemap(pages):
    rows = []
    for url, text in sorted(pages.items()):
        modified = article_dates(text)[1]
        rows.append(f"<url><loc>{escape(url)}</loc>{f'<lastmod>{modified}</lastmod>' if modified else ''}</url>")
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    space = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    return {"sitemap.xml": f"{head}<urlset {space}>\n" + "\n".join(rows) + "\n</urlset>\n",
            # 今のサイトが検索エンジンに知らせている名前でも読めるようにする
            "sitemap_index.xml": f"{head}<sitemapindex {space}>\n<sitemap><loc>{ORIGIN}/sitemap.xml</loc></sitemap>\n</sitemapindex>\n"}


# ---- 出来上がりの検査

class Parts(HTMLParser):
    """ページの中のリンク・画像などの参照先と、id を集める。"""
    def __init__(self, text):
        super().__init__()
        self.refs, self.ids, self.json = set(), set(), None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        self.ids.add(attrs.get("id"))
        for name, value in attrs.items():
            if name in ("href", "src", "poster", "data-src", "data-source", "data-clip-src", "data-target") and "data-editorial-browser" not in attrs:
                if name not in ("data-source", "data-target") or "/" in value:
                    self.refs.add(value)
            elif name in ("srcset", "imagesrcset"):
                self.refs.update(part.split()[0] for part in value.split(",") if part.strip())
        self.json = "" if tag == "script" and attrs.get("type") == "application/json" else None

    def handle_data(self, data):
        if self.json is not None:
            self.json += data

    def handle_endtag(self, tag):
        if tag == "script" and self.json:
            self.walk(json.loads(self.json))
        self.json = None

    def walk(self, value):
        if isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                self.walk(item)
        elif isinstance(value, str) and "<a " in value:
            self.refs |= Parts(value).refs
        elif isinstance(value, str) and re.fullmatch(r"(?:\.\./)+[\w%./-]+(?:[?#]\S*)?", value):
            self.refs.add(value)


def check(files, pages, indexed, rows, redirects, base, live):
    """files は出力した全ファイルの名前、pages はそのうちページの中身。"""
    problems, linked = [], {"index.html"}
    parts = {}
    for page, text in pages.items():
        try:
            parts[page] = Parts(text)
        except ValueError as error:
            raise ValueError(f"{page}: ページの中のデータ（見積もりの値段表など）の書き方が正しくありません。数字にカンマを付けていないか、"
                             f"カンマや引用符が余っていないかを見てください（{error}）") from error

    def exists(path):
        path = unquote(path)
        return path + "index.html" if path.endswith("/") or not path else path

    for page, text in pages.items():
        here = ORIGIN + base + quote(path_of(page))
        for ref in parts[page].refs:
            url = urlsplit(urljoin(here, ref))
            if f"{url.scheme}://{url.netloc}" != ORIGIN:
                continue
            if not url.path.startswith(base):
                problems.append(f"{page}: 公開フォルダの外を指しています {ref}")
                continue
            target = exists(url.path[len(base):])
            if target != page:
                linked.add(target)
            if target not in files:
                problems.append(f"{page}: リンク先がありません {ref}")
            elif "index.html" in url.path:
                problems.append(f"{page}: index.html 付きのリンクが残っています {ref}")
            elif url.fragment and target in parts and "=" not in url.fragment and unquote(url.fragment) not in parts[target].ids:
                print(f"  お知らせ: {page} のリンク {ref} は、ページ内の目印が見つかりません", file=sys.stderr)
        if 'data-delivery="preview"' in text:
            problems.append(f"{page}: フォームが送信しない設定のままです")
        tags = text.count(f"'{CONF['gtm']}'")
        if tags != (1 if live and page != "showroom/viewer.html" else 0):
            problems.append(f"{page}: 計測タグの数が違います（{tags}）")
    if live:
        titles = {}
        for url, page in indexed.items():
            text = pages[page]
            titles.setdefault(one(r"<title>(.*?)</title>", text, "題名"), []).append(page)
            if text.count(f'<link rel="canonical" href="{escape(url)}">') != 1 or "noindex" in text:
                problems.append(f"{page}: 検索の設定が正しくありません")
            if page not in linked:
                problems.append(f"{page}: どのページからもリンクされていません（下書きや控えか、一覧への足し忘れ）")
            json.loads(one(r'<script type="application/ld\+json">(.*?)</script>', text, "構造化データ"))
        problems += [f"題名が同じページがあります {same}" for same in titles.values() if len(same) > 1]
    for row in rows:
        if exists(row["new"][1:]) not in files:
            problems.append(f"旧URL {row['old']} の行き先 {row['new']} がありません")
    for url in CONF["titles"]:
        if exists(url[1:]) not in pages:
            problems.append(f"config.json の titles にある {url} のページがありません")
    for old, new in redirects.items():
        if exists(old[1:]) in files:
            problems.append(f"{old} には新しいページがあるのに、旧URLの表で {new} へ転送する設定になっています")
        if new in redirects:
            problems.append(f"{old} の転送先 {new} が、さらに転送されます")
    return problems


# 値段の枠（商品のカードと、商品ページの見出しの下）。「本体価格（税別）」などの名前、税別、税込
PRICE_BOX = r'<span class="p-price-label">([^<]*)</span><strong>([^<]*)</strong><span class="p-price-tax">([^<]*)</span>'
# 本体価格が「機種・税別・税込」の順に書かれている、ほかの形（トップのカード、比較のデータ）
PRICED = [r'<h3>(R\d+)</h3>(?:(?!<h3>).)*?<strong>([\d.]+)</strong>万円(?:(?!<h3>).)*?税込 ([\d,]+)円',
          r'"id":\s*"(R\d+)"(?:(?!"id":).)*?"price":\s*"([\d,]+)円",\s*"basis":\s*"[^"]*税込 ([\d,]+)円']


def check_prices(pages):
    """見積もりの値段表と、ページに書いた値段がそろっているか。1か所だけ直したまま公開しないように見る。"""
    tables = {page: json.loads(found[1]) for page, text in pages.items()
              if (found := re.search(r'id="estimate-catalog-data">(.*?)</script>', text, re.S))}
    table = tables["estimate/index.html"]
    problems = [f"{page}: 見積もりの値段表が、費用見積のページ（estimate/）と違います" for page in tables if tables[page] != table]
    items = [item for group in table.values() if isinstance(group, list) for item in group if item.get("price")]
    for item in items:
        if not isinstance(item["price"], int):
            raise ValueError(f'estimate/index.html: 見積もりの値段表の price は、1350000 のように数字だけで書いてください（{item["price"]}）')
    models = {item["code"]: item["price"] for item in items if "code" in item}
    labels = {item.get("label") or item["name"]: f'{item["price"]:,}' for item in items}

    def boxes(text):
        return {name: re.findall(r"([\d,]+)円", f"{net} {tax}") for name, net, tax in re.findall(PRICE_BOX, text)}

    heads = {page: boxes(text.split("data-product-id")[0]) for page, text in pages.items()}     # 商品ページの見出しの下
    for page, text in pages.items():
        found = [hit for shape in PRICED for hit in re.findall(shape, text, re.S)]
        if own := re.fullmatch(r"products/(r\d+)/index\.html", page):
            found += [(own[1].upper(), *hit) for hit in [price for name, price in heads[page].items() if name.startswith("本体価格")]
                      + re.findall(r"本体価格</dt><dd>([\d,]+)円（税別）／([\d,]+)円（税込）", text) if len(hit) == 2]
        for code, net, tax in found:
            right = models.get(code)
            if right and (net not in (f"{right:,}", f"{right / 10000:g}") or tax != f"{right * 11 // 10:,}"):
                problems.append(f"{page}: {code} の本体価格（{net} / 税込 {tax}）が、見積もりの値段表の {right:,}円 と違います")
        # 商品のカード（オプション品やストーブも）は、行き先の商品ページと同じ値段か
        for card in re.findall(r'<article class="p-product-card".*?</article>', text, re.S):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(page), re.search(r'href="([^"#?]+)', card)[1])) + "/index.html"
            for name, price in boxes(card).items():
                right = heads.get(target, {}).get(name)
                if right and price != right:
                    problems.append(f'{page}: {path_of(target)} のカードの{name}（{" / 税込 ".join(price)}）が、その商品のページの {" / 税込 ".join(right)} と違います')
        # 見積もりの画面の、選択欄と地域別の配送料
        for label, price in re.findall(r">([^<>｜]+?)(?: ｜ |<small>)([\d,]+)円", text) if page in tables else []:
            if labels.get(label, price) != price:
                problems.append(f"{page}: 選択欄の {label}（{price}円）が、見積もりの値段表の {labels[label]}円 と違います")
        for area in table["shipping"] if "estimate-freight-table" in text else []:
            right = f'{area["base"]:,}円<small>追加1台 ＋{area["base"] * area["extra_percent"] // 100:,}円'
            if f'<strong>{area["area"]}</strong><span>{right}' not in text:
                problems.append(f'{page}: 「地域別の配送料を見る」の {area["area"]} が、見積もりの値段表（{plain(right)}）と違います')
    # 書き方の形が変わっても、値段そのものがどこにもなければ気づけるようにする
    for item in items:
        where = f'products/{item["code"].lower()}/' if "code" in item else "products/"
        if not any(re.search(rf'(?<![\d,]){item["price"]:,}円', text) for page, text in pages.items() if page.startswith(where)):
            problems.append(f'{where}: 見積もりの値段表にある {item.get("code") or item["label"]} の値段が、「{item["price"]:,}円」の形で出てきません')
    return problems


def build(source, out, stage):
    if stage not in ("preview", "live"):
        raise ValueError(f"config.json の stage は preview か live にしてください（今は {stage}）")
    live = stage == "live"
    base = "/" if live else f"/{CONF['folder']}/"
    rows, redirects, moved = read_old_urls()
    if out.exists():
        raise ValueError(f"{out} がすでにあります。消してから実行してください")

    pages = {}
    for path in sorted(source.rglob("*.html")):
        pages[path.relative_to(source).as_posix()] = path.read_text("utf-8")

    done, indexed = {}, {}

    def finish(page, text):
        target = moved.get(folder_of(page), folder_of(page)).strip("/")
        target = posixpath.join(target, posixpath.basename(page))
        url = ORIGIN + base + quote(path_of(target))
        if page.startswith("column/") and page != "column/index.html":
            text = swap('href="../../news/index.html">コラム</a>', 'href="../../column/index.html">コラム</a>', text)
            text = swap('<li><a href="../../news/index.html">お知らせ</a></li>', '<li><a href="../../column/index.html">コラム</a></li>', text)
            links = article_links(pages["news/index.html"], "journal-data", "ほかのコラムの一覧", "column", page)
            text = swap('<div class="article-back">', links + '<div class="article-back">', text)
        for listing, name, title in (("news/index.html", "journal-data", "記事の一覧"), ("stories/index.html", "stories-data", "導入事例の一覧")):
            if page == listing:
                mark = f'<script type="application/json" id="{name}">'
                text = swap(mark, article_links(text, name, title) + mark, text)
        if 'class="full-footer"' in text:
            # 旧サイトでは全ページにあった、コラムの一覧への入口
            news = one(r'(<a href="(?:\.\./)*news/index\.html">お知らせ</a>)<a href="(?:\.\./)*terms/index\.html">', text, "フッターのお知らせのリンク")
            text = swap(news + '<a href="', news + news.replace("news/", "column/").replace("お知らせ", "コラム") + '<a href="', text)
        if page == "index.html":
            # 旧サイトの「/#contact」のリンクから、お問い合わせの場所へ着くようにする
            text = swap('<section class="inquiry-page home-inquiry"', '<span id="contact"></span><section class="inquiry-page home-inquiry"', text)
        if "/" + path_of(target) in CONF["titles"]:
            text = set_text(text, CONF["titles"]["/" + path_of(target)])
        text = tidy_links(text, page, moved)
        hidden = page in ("404.html", "showroom/viewer.html") or 'http-equiv="refresh"' in text
        if page == "404.html":
            text = absolute_links(text, base)
        if "data-inquiry-form " in text:
            text = with_form(text, page)
        if live and not hidden:
            text = for_search(text, url)
            indexed[url] = target
        if live and page != "showroom/viewer.html":
            text = with_tags(text)
            if "data-estimator" in text or "data-inquiry-form " in text:
                text = with_estimate_events(text, page)
        done[target] = text

    page = "column/index.html"
    try:
        pages.setdefault(page, column_index(pages["news/index.html"]))
        for page, text in pages.items():
            finish(page, text)
    except (ValueError, AttributeError) as error:
        raise ValueError(f"site/{page} を公開用に直せませんでした: {error}") from error

    shutil.copytree(source, out, ignore=shutil.ignore_patterns("*.html", "robots.txt", ".DS_Store"))
    shutil.copytree(HERE / "public", out, dirs_exist_ok=True)
    extra = {".htaccess": htaccess(redirects, base, live), **sitemap({u: done[p] for u, p in indexed.items()})}
    for name, text in {**done, **extra}.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for folder in sorted((p for p in out.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()          # 名前を変えたコラムの、空になったフォルダ

    files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    problems = check(files, done, indexed, rows, redirects, base, live) + check_prices(done)
    script = (out / "assets/support.js").read_text("utf-8")
    problems += [f"assets/support.js に {word} がありません（フォームが送信できなくなります）"
                 for word in ("rinkInquiryToken", "rinkInquiryTidy", "data-inquiry-extra", "rink:inquiry-sent", "api/inquiry.php") if word not in script]
    if problems:
        shutil.rmtree(out)
        raise ValueError("公開用のファイルを作れませんでした\n  " + "\n  ".join(problems[:40]))
    print(f"{out}: {'本番用' if live else '確認用'} {len(done)}ページ（検索に載せる {len(indexed)}）、旧URLの転送 {len(redirects)}件、全{len(files)}ファイル")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="公開用のファイル一式を作る")
    parser.add_argument("--source", type=Path, default=HERE.parent / "site")
    parser.add_argument("--out", type=Path, default=HERE.parent / "_public")
    parser.add_argument("--stage", choices=["preview", "live"], default=CONF["stage"])
    args = parser.parse_args()
    try:
        build(args.source, args.out, args.stage)
    except ValueError as error:
        sys.exit(f"::error::{error}".replace("\n", "%0A") if os.environ.get("GITHUB_ACTIONS") else str(error))
