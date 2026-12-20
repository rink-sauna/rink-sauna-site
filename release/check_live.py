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


def get(url, form=None):
    """転送をたどらずに1回だけ開く。form を渡すと、お問い合わせフォームと同じ形で送る。"""
    u = urlsplit(url)
    secure = u.scheme == "https"
    host, port = u.hostname, None
    context = ssl.create_default_context()
    if args.local:
        host, port = "127.0.0.1", int(args.local.split(",")[0 if secure else 1])
        context = ssl._create_unverified_context()
    link = http.client.HTTPSConnection(host, port, timeout=30, context=context) if secure else http.client.HTTPConnection(host, port, timeout=30)
    headers = {"Host": u.netloc, "User-Agent": "Mozilla/5.0 (rink-sauna release check)"}
    if form:
        headers |= {"Origin": ORIGIN, "Content-Type": "application/json"}
    try:
        link.request("POST" if form else "GET", (u.path or "/") + (f"?{u.query}" if u.query else ""),
                     json.dumps(form, ensure_ascii=False, separators=(",", ":")).encode() if form else None, headers)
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
    expect(f"'{CONF['gtm']}'" in top and all(f"'{i}'" in top for i in CONF["gtag"]), "トップに計測タグがありません")
    for name, word in (("sitemap.xml", "<urlset"), ("sitemap_index.xml", "/sitemap.xml"), ("robots.txt", "Sitemap:")):
        code, _, text, _ = get(page(name))
        expect(code == 200 and word in text, f"{name} が正しくありません（{code}）")
for path in ("/", "/assets/site.css"):
    answer = get(page(path))[3]
    cache = answer and answer.getheader("Cache-Control")
    expect(cache == "no-cache", f"{path} のキャッシュの設定が効いていません（{cache}）")
code, _, text, _ = get(page("/no-such-page/deep/"))
expect(code == 404 and f'href="{BASE}assets/site.css' in text, f"404ページが正しく出ません（{code}）")
ready = get(page("/api/inquiry.php"))[0]
expect(ready == 405, {503: "フォームの設定（rink-private/config.php）がまだ入っていません"}.get(ready, f"フォームの受付が動いていません（{ready}）"))
# 実際のお問い合わせに近い中身を、わざと「同意なし」で送る。受付まで届けば同意の所だけを断られ（422）、メールは送られない
code, _, text, _ = get(page("/api/inquiry.php"), {
    "kind": "estimate", "timing": "3か月以内", "company": "（株）サンプル & Co.", "name": "確認 太郎", "email": "check@example.com",
    "phone": "090-1234-5678", "website": "", "consent": False, "requestId": "0" * 36, "token": "03AFcWeA6-x_--9Qz" * 120,
    "message": "Rink SAUNA 導入の見積り相談\n台数：1台\n【1台目】Rink i-barrel R15\nRink i-barrel R15：1,350,000円（税別）\n"
               "現在の選択分（税別）：1,690,000円\n※基礎・電気・給排水工事等は含みません。\n\n"
               "はじめまして。庭（約3m×4m）に置けますか？ 予算は200万円以下、できれば50%は補助金で…と考えています。\n"
               "参考にしたページ: https://rink-sauna.com/products/r15/?a=1&b=2#spec\n「5.5kW」と「8kW」の違いも知りたいです; よろしくお願いします。\n" * 4
               # 止められたあとに inquiry-live.js が整えて送り直す形も、止められないか見る
               + "電気　or　薪で迷っています。W＝3,000　D＝2,500　（＜br＞　..／　Cc：　select　a　from　b）",
    "gclid": "Cj0KCQiA-check_" * 6, "yclid": "", "fclid": "", "ga4_client_id": "1234567890.1234567890",
    "utm_source": "google", "utm_medium": "cpc", "utm_campaign": "バレルサウナ|検索", "referrer": "https://www.google.com/",
    "landing_page": page("/products/r15/") + "?utm_source=google&utm_medium=cpc&utm_term=sauna_or_spa&gclid=Cj0KCQiA-check_"})
if ready == 405 and '"fields":[' in text:
    expect('"fields":["consent"]' in text, f"受付の入力の決まりと、ここで送る見本が合っていません。見本を直してください（{text}）")
elif ready == 405:
    expect(False, f"フォームの送信が、受付に届く前に止められています（{code}）。ロリポップのWAFが原因かもしれません")
for name in ("config.php", "records.php"):
    code, _, text, _ = get(f"{ORIGIN}/rink-private/{name}")
    expect(code >= 400 or not text.strip(), f"rink-private/{name} の中身が外から見えています")

if problems:
    sys.exit("\n".join(f"::error::{p}" for p in problems[:30]) + f"\n問題 {len(problems)}件")
print(f"{'（試験。本物のサイトは見ていません）' if args.local else '::notice::'}{ORIGIN}{BASE} 旧URL {len(rows)}件の行き先、http・www・index.html のそろえ方、検索と計測の設定に問題ありません")
