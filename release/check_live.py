"""公開したサイトを外から開いて確かめる。旧URL（old-urls.csv）の行き先、検索の設定、フォームの準備など。

    python release/check_live.py                  切替後の本番
    python release/check_live.py --folder         切替前の確認用フォルダ
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import http.client
import json
from pathlib import Path
import ssl
import sys
from urllib.parse import quote, urlsplit

HERE = Path(__file__).resolve().parent
CONF = json.loads((HERE / "config.json").read_text("utf-8"))
ORIGIN = CONF["origin"]
HOST = urlsplit(ORIGIN).hostname

parser = argparse.ArgumentParser()
parser.add_argument("--folder", action="store_true", help="切替前の確認用フォルダを見る")
parser.add_argument("--local", metavar="HTTPS,HTTP", help="試験用: このPCの、指定した2つのポートにつなぐ")
args = parser.parse_args()
BASE = f"/{CONF['folder']}/" if args.folder else "/"
problems = []


def get(url):
    """転送をたどらずに1回だけ開く。"""
    u = urlsplit(url)
    secure = u.scheme == "https"
    host, port = u.hostname, None
    context = ssl.create_default_context()
    if args.local:
        host, port = "127.0.0.1", int(args.local.split(",")[0 if secure else 1])
        context = ssl._create_unverified_context()
    link = http.client.HTTPSConnection(host, port, timeout=30, context=context) if secure else http.client.HTTPConnection(host, port, timeout=30)
    try:
        link.request("GET", (u.path or "/") + (f"?{u.query}" if u.query else ""),
                     headers={"Host": u.netloc, "User-Agent": "Mozilla/5.0 (rink-sauna release check)"})
        answer = link.getresponse()
        return answer.status, answer.getheader("Location"), answer.read().decode("utf-8", "replace"), answer
    except (OSError, http.client.HTTPException) as error:
        return 0, f"つながりません: {error}", "", None
    finally:
        link.close()


def expect(ok, message):
    if not ok:
        problems.append(message)


def page(path):
    return ORIGIN + BASE + quote(path.lstrip("/"))


def redirect(url, to, status):
    code, location, _, _ = get(url)
    expect(code == status and location == to, f"{url} → {code} {location}（正しくは {status} {to}）")


def old_url(number, row):
    old, new = row["old"], row["new"]
    if old == new:
        code = get(page(old))[0]
        expect(code == 200, f"{old} が開けません（{code}）")
        return
    redirect(page(old), page(new), CONF["redirect_status"])
    if not args.local and number % 20:
        return      # 本番では、URLの細かい形の違いは一部だけ見て、サーバーに負担をかけない
    redirect(page(old).rstrip("/") + "?gclid=test", page(new) + "?gclid=test", CONF["redirect_status"])
    redirect(page(old).replace("https://", "http://www."), page(new), CONF["redirect_status"])
    code = get(page(new))[0]
    expect(code == 200, f"{old} の行き先 {new} が開けません（{code}）")


with open(HERE / "old-urls.csv", encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
with ThreadPoolExecutor(6) as pool:
    list(pool.map(old_url, range(len(rows)), rows))

for start in ("http://", "http://www.", "https://www."):
    redirect(f"{start}{HOST}{BASE}products/r15/?a=1", page("/products/r15/") + "?a=1", 301)
    redirect(f"{start}{HOST}{BASE}", page("/"), 301)
redirect(page("/products/index.html"), page("/products/"), 301)
redirect(page("/index.html") + "?b=2", page("/") + "?b=2", 301)
code, location, _, _ = get(page("/products"))
expect(code in (301, 302) and location in (page("/products/"), BASE + "products/"), f"/products → {code} {location}")

code, _, top, _ = get(page("/"))
expect(code == 200 and "<title>" in top, f"トップが開けません（{code}）")
if args.folder:
    expect('content="noindex,nofollow"' in top and CONF["gtm"] not in top, "確認用なのに、検索や計測が有効になっています")
else:
    expect(f'<link rel="canonical" href="{ORIGIN}/">' in top and "noindex" not in top, "トップの検索の設定が正しくありません")
    expect(f"'{CONF['gtm']}'" in top and all(f"'{i}'" in top for i in [*CONF["gtag"], CONF["clarity"]]), "トップに計測タグがありません")
    for name, word in (("sitemap.xml", "<urlset"), ("sitemap_index.xml", "/sitemap.xml"), ("robots.txt", "Sitemap:")):
        code, _, text, _ = get(page(name))
        expect(code == 200 and word in text, f"{name} が正しくありません（{code}）")
for path in ("/", "/assets/site.css"):
    answer = get(page(path))[3]
    cache = answer and answer.getheader("Cache-Control")
    expect(cache == "no-cache", f"{path} のキャッシュの設定が効いていません（{cache}）")
code, _, text, _ = get(page("/no-such-page/deep/"))
expect(code == 404 and f'href="{BASE}assets/site.css' in text, f"404ページが正しく出ません（{code}）")
code = get(page("/api/inquiry.php"))[0]
expect(code == 405, {503: "フォームの設定（rink-private/config.php）がまだ入っていません"}.get(code, f"フォームの受付が動いていません（{code}）"))
for name in ("config.php", "records.php"):
    code, _, text, _ = get(f"{ORIGIN}/rink-private/{name}")
    expect(code >= 400 or not text.strip(), f"rink-private/{name} の中身が外から見えています")

if problems:
    sys.exit("\n".join(f"::error::{p}" for p in problems[:30]) + f"\n問題 {len(problems)}件")
print(f"::notice::{ORIGIN}{BASE} 旧URL {len(rows)}件の行き先、http・www・index.html のそろえ方、検索と計測の設定に問題ありません")
