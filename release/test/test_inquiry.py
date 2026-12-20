"""フォームの受付（api/inquiry.php）を実際に動かして試す。run.sh から使う。"""
from concurrent.futures import ThreadPoolExecutor
import email
import email.policy
import http.server
import json
from pathlib import Path
import re
import ssl
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid

HERE = Path(__file__).resolve().parent
WORK = Path(sys.argv.pop(1))
MAIL, AFTER, BEFORE = WORK / "mail", WORK / "after/rink-private", WORK / "before/rink-private"
CONFIG = """<?php return ['to' => ['notice@example.com'], 'bcc' => ['copy@example.com'], 'reply_to' => 'reply@example.com',
    'test_to' => 'test@example.com', 'recaptcha_secret' => 'secret', 'recaptcha_url' => 'http://127.0.0.1:8099/'];"""
NOTICE = "Rink｜HPお問合せ 種別：見積依頼"


class Recaptcha(http.server.BaseHTTPRequestHandler):
    """Googleの代わりに答える。送られてきた token の名前で答えを変える"""
    answers = {"good": {"success": True, "score": 0.5, "action": "inquiry"},
               "robot": {"success": True, "score": 0.4, "action": "inquiry"},
               "other": {"success": True, "score": 0.9, "action": "login"},
               "expired": {"success": False, "error-codes": ["timeout-or-duplicate"]},
               "wrong-key": {"success": False, "error-codes": ["invalid-input-secret"]}}

    def do_POST(self):
        sent = dict(p.split("=") for p in self.rfile.read(int(self.headers["Content-Length"])).decode().split("&"))
        answer = self.answers.get(sent["response"])
        self.send_response(200 if answer and sent["secret"] == "secret" else 500)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode() if answer else b"<html>error</html>")

    def log_message(self, *args):
        pass


def inquiry(**change):
    return {"kind": "estimate", "timing": "3か月以内", "company": "株式会社サンプル", "name": "試験 太郎", "email": "customer@example.com",
            "phone": "０９０ー１２３４ー５６７８", "message": "Rink SAUNA 導入の見積り相談\r\n\r\n台数：1台\n\nよろしくお願いします。", "consent": True,
            "website": "", "gclid": "TESTGCLID", "yclid": "null", "fclid": "", "ga4_client_id": "123.456", "utm_source": "google",
            "referrer": "undefined", "landing_page": "https://rink-sauna.com/?gclid=TESTGCLID",
            "requestId": str(uuid.uuid4()), "token": "good", **change}


def call(data, path="/api/inquiry.php", port=8443, method="POST", **headers):
    body = data if isinstance(data, (bytes, type(None))) else json.dumps(data).encode()
    request = urllib.request.Request(f"https://127.0.0.1:{port}{path}", body, {
        "Host": "rink-sauna.com", "Origin": "https://rink-sauna.com", "Content-Type": "application/json", **headers}, method=method)
    try:
        answer = urllib.request.urlopen(request, context=ssl._create_unverified_context(), timeout=30)
    except urllib.error.HTTPError as error:
        answer = error
    text = answer.read().decode()
    return answer.status, json.loads(text) if path.endswith("inquiry.php") else text


def mails():
    """届いたメールを取り出す。中身は（sendmailへの指定、受け取ったままの文字、読み解いたメール）"""
    found = []
    for path in sorted(MAIL.iterdir()):
        options, raw = path.read_bytes().split(b"\n", 1)
        found.append((options.decode(), raw, email.message_from_bytes(raw, policy=email.policy.default)))
        path.unlink()
    return found


def body(mail):
    return mail.get_content().replace("\r\n", "\n")


class Inquiry(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        mails()
        for folder in (AFTER, BEFORE):
            (folder / "config.php").write_text(CONFIG)
            (folder / "records.php").unlink(missing_ok=True)
        (WORK / "mail-is-down").unlink(missing_ok=True)

    def accepted(self, data, **options):
        status, answer = call(data, **options)
        self.assertEqual((status, answer["ok"]), (201, True), answer)
        self.assertRegex(answer["reference"], r"^RINK-\d{8}-[0-9A-F]{6}$")
        return answer["reference"], mails()

    def refused(self, status, data, fields=(), **options):
        got, answer = call(data, **options)
        self.assertEqual((got, answer["ok"], sorted(answer.get("fields", []))), (status, False, sorted(fields)), answer)
        self.assertEqual(mails(), [])

    def test_通知と自動返信の中身(self):
        reference, (notice, reply) = self.accepted(inquiry())
        for options, raw, mail in (notice, reply):
            self.assertIn("-fcontact@rink-sauna.com", options)
            self.assertEqual(mail["From"], "Rink SAUNA <contact@rink-sauna.com>")
            self.assertEqual(mail.get_content_type(), "text/plain")
            self.assertEqual(mail.defects, [])
            self.assertLessEqual(max(map(len, raw.splitlines())), 78)
        self.assertEqual((notice[2]["To"], notice[2]["Bcc"], notice[2]["Subject"]), ("notice@example.com", "copy@example.com", NOTICE))
        self.assertIsNone(notice[2]["Reply-To"])
        self.assertEqual((reply[2]["To"], reply[2]["Bcc"], reply[2]["Reply-To"], reply[2]["Subject"]),
                         ("customer@example.com", None, "reply@example.com", "国産ヒノキ・バレルサウナ Rink SAUNA｜お問合せ"))
        for mail, name in ((notice[2], "notice.txt"), (reply[2], "reply.txt")):
            self.assertEqual(body(mail), (HERE / name).read_text("utf-8").replace("{reference}", reference))

    def test_入力は残さない(self):
        self.accepted(inquiry())
        saved = (AFTER / "records.php").read_text()
        self.assertTrue(saved.startswith("<?php http_response_code(404); exit; ?>\n"))
        self.assertNotRegex(saved, "customer|127.0.0.1|090|試験|\\\\u")

    def test_同じ送信は一度だけ届く(self):
        data = inquiry()
        reference, sent = self.accepted(data)
        self.assertEqual(len(sent), 2)
        self.assertEqual(self.accepted(data), (reference, []))

    def test_同時に二重で送られても一度だけ届く(self):
        data = inquiry()
        with ThreadPoolExecutor(4) as pool:
            answers = [a[0] for a in pool.map(call, [data] * 4)]
        self.assertTrue(set(answers) <= {201, 409} and 201 in answers, answers)
        self.assertEqual(len(mails()), 2)

    def test_機械の送信は断る(self):
        (AFTER / "error.log").unlink(missing_ok=True)
        for token in ("robot", "other", "expired", ""):
            self.refused(403, inquiry(token=token))
        self.assertEqual((AFTER / "error.log").read_text("utf-8").count("機械の送信と判定して断りました"), 4)

    def test_確認できないときは通知だけ届く(self):
        for token in ("wrong-key", "google-is-down"):
            _, sent = self.accepted(inquiry(token=token))
            self.assertEqual([m[2]["To"] for m in sent], ["notice@example.com"])
            self.assertIn("\n自動返信: 送っていません", body(sent[0][2]))
            self.refused(403, inquiry(token=token, website="http://example.com"))

    def test_人と確認できれば隠し欄が埋まっていても届く(self):
        self.assertEqual(len(self.accepted(inquiry(website="株式会社"))[1]), 2)

    def test_記録できなくても通知は届く(self):
        (AFTER / "records.php").mkdir()
        self.addCleanup((AFTER / "records.php").rmdir)
        self.assertEqual([m[2]["To"] for m in self.accepted(inquiry())[1]], ["notice@example.com"])

    def test_送れなかったらやり直せる(self):
        data = inquiry()
        (WORK / "mail-is-down").touch()
        self.assertEqual(call(data)[0], 503)
        mails()
        (WORK / "mail-is-down").unlink()
        self.assertEqual(len(self.accepted(data)[1]), 2)

    def test_続けて送りすぎると止める(self):
        for _ in range(20):
            self.accepted(inquiry())
        self.refused(429, inquiry())

    def test_受付の記録による判断(self):
        def records(rows):
            (AFTER / "records.php").write_text("<?php http_response_code(404); exit; ?>\n" + json.dumps({"key": "k", "rows": rows}))
        now, data = int(time.time()), inquiry()
        records({str(n): {"reference": "x", "ip": str(n), "at": now, "sent": True} for n in range(60)})
        self.refused(429, data)                                             # 全体で1時間に60件まで
        row = {"reference": "x", "ip": "x", "at": now, "sent": False}
        records({data["requestId"]: row})
        self.refused(409, data)                                             # 同じ送信がまだ処理中
        records({data["requestId"]: {**row, "at": now - 61}})
        self.assertEqual(len(self.accepted(data)[1]), 2)                    # 途中で止まっていたら、やり直せる

    def test_入力の確認(self):
        for field, values in {"kind": ["", "materials", None], "timing": ["", "来年"], "name": ["", " 　", "あ" * 101, ["配列"]], "company": ["あ" * 161],
                              "email": ["", "a", "a@b", "a@example.com\nBcc: b@example.com", "a b@example.com", "<a@example.com>", "a@example.com,b@example.com"],
                              "phone": ["", "12345678", "1234567890123456", "090-1234-567八"], "message": ["あ" * 6001], "consent": [False, "true", None]}.items():
            for value in values:
                with self.subTest(field=field, value=str(value)[:30]):
                    self.refused(422, inquiry(**{field: value}), [field])
        for phone in ("0983-25-0000", "+81 90 1234 5678", "(090)1234.5678"):
            self.assertIn(f"お電話：{phone}\n", body(self.accepted(inquiry(phone=phone))[1][0][2]))

    def test_余計な宛先や項目を足せない(self):
        _, sent = self.accepted(inquiry(name="試験\r\nBcc: x@example.com", company="A\nお名前：別人", gclid="1\n---\n以上"))
        self.assertEqual([m[2]["To"] for m in sent], ["notice@example.com", "customer@example.com"])
        self.assertIsNone(sent[1][2]["Bcc"])
        lines = body(sent[0][2]).split("\n")
        self.assertIn("お名前：試験 Bcc: x@example.com", lines)
        self.assertIn("会社名：A お名前：別人", lines)
        self.assertIn("Google Click ID: 1 --- 以上", lines)

    def test_種別が相談のとき(self):
        _, sent = self.accepted(inquiry(kind="consult", company="", message=""))
        self.assertEqual(sent[0][2]["Subject"], "Rink｜HPお問合せ 種別：導入相談・資料請求")
        self.assertIn("種別：導入相談・資料請求\n導入時期：3ヶ月\n\n会社名：\nお名前：試験 太郎\n", body(sent[0][2]))

    def test_画面の選択肢はどれも受け付ける(self):
        for page in ("index.html", "contact/index.html"):
            text = (WORK / "after/rink-site" / page).read_text("utf-8")
            timings = re.findall(r"<option>(.*?)</option>", re.search(r'<select[^>]*name="timing".*?</select>', text, re.S)[0])
            self.assertGreater(len(timings), 1)
            for timing in timings:
                self.accepted(inquiry(timing=timing))
            for kind in re.findall(r'name="kind" value="(.*?)"', text):
                self.accepted(inquiry(kind=kind))

    def chrome(self, page):
        """計測タグのない確認用のページをChromeで開き、動いたあとの画面の中身を返す"""
        try:
            seen = subprocess.run([
                "google-chrome", "--headless", "--no-sandbox", "--ignore-certificate-errors", f"--user-data-dir={WORK / 'chrome'}",
                "--host-resolver-rules=MAP rink-sauna.com 127.0.0.1:9443, MAP * ~NOTFOUND", "--virtual-time-budget=5000",
                "--dump-dom", f"https://rink-sauna.com/rink-site/{page}"], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.TimeoutExpired):
            seen = ""
        if "data-inquiry-submit" not in seen:
            self.skipTest("Chromeでページを開けませんでした")      # 試験の機械の都合で、公開を止めない
        return seen

    def test_画面の送信ボタンが押せる(self):
        """support.js が途中で止まると、ボタンは押せないまま残る"""
        for page in ("", "contact/"):
            button = re.search(r"<button[^>]*data-inquiry-submit[^>]*>", self.chrome(page))[0]
            self.assertNotIn("disabled", button, "フォームの部品が欠けているか、support.js が途中で止まっていて、送信できません")

    def test_WAFに止められたら整えて送り直す(self):
        """ロリポップのWAFの代わり（run.sh の waf.php）に止められる文と広告のURLを、画面から送る"""
        folder = BEFORE.parent / "rink-site/contact"
        (folder / "try.html").write_text((folder / "index.html").read_text("utf-8") + """<script>addEventListener('load', () => {
            const form = document.querySelector('[data-inquiry-form]');
            for (const [name, value] of Object.entries({
                name: '試験 太郎', email: 'a+b=c@example.com', phone: '(090) 1234-5678', timing: '未定', message: 'Rink SAUNA 導入の見積り相談\\nR15 or R18\\n幅 W=3,000mm（税込）',
                gclid: 'T-1_x', landing_page: 'https://rink-sauna.com/?utm_term=%E6%9C%A8%20or+b&gclid=T-1_x' })) form.elements.namedItem(name).value = value;
            form.elements.namedItem('consent').checked = true;
            window.rinkInquiryToken = () => 'good';
            form.requestSubmit();
        });</script>""", "utf-8")
        seen, sent = self.chrome("contact/try.html"), mails()
        self.assertRegex(seen, r"RINK-\d{8}-[0-9A-F]{6}")
        self.assertEqual([m[2]["To"] for m in sent], ["test@example.com", "a+b=c@example.com"])
        notice = body(sent[0][2])
        for line in ("お名前：試験　太郎", "お電話：(090) 1234-5678", "コメント：Rink SAUNA 導入の見積り相談", "R15　or　R18", "幅　W＝3,000mm（税込）", "Google Click ID: T-1_x",
                     "初回ランディングページ: https://rink-sauna.com/?utm_term=%E6%9C%A8_or_b&gclid=T-1_x"):
            self.assertIn(line, notice.split("\n"))

    def test_正しくない送り方(self):
        self.refused(403, inquiry(), Origin="https://example.com")
        self.refused(415, inquiry(), **{"Content-Type": "text/plain"})
        self.refused(400, b"{")
        self.refused(400, inquiry(requestId="1"))
        self.refused(413, inquiry(message="あ" * 30000))
        self.refused(405, None, method="GET")

    def test_設定がないときは受け付けない(self):
        (AFTER / "config.php").unlink()
        self.refused(503, None, method="GET")
        (AFTER / "error.log").unlink(missing_ok=True)
        self.refused(503, inquiry())
        self.assertRegex((AFTER / "error.log").read_text("utf-8"), r"\A\[[^\n]+\] inquiry\.php: 宛先が設定されていません\n\Z")
        sample = (HERE.parent / "server/config.sample.php").read_text("utf-8")
        (AFTER / "config.php").write_text(sample)
        self.refused(503, inquiry())

    def test_切替前の宛先(self):
        """試し送りの宛先があれば、そこだけに届く。なければ、本番と同じ宛先に届く"""
        for test_to, notice in (("test@example.com", ("test@example.com", None)), ("", ("notice@example.com", "copy@example.com"))):
            (BEFORE / "config.php").write_text(CONFIG.replace("test@example.com", test_to))
            _, sent = self.accepted(inquiry(), path="/rink-site/api/inquiry.php", port=9443)
            self.assertEqual([(m[2]["To"], m[2]["Bcc"]) for m in sent], [notice, ("customer@example.com", None)])
        for name in ("config.php", "records.php"):      # 切替前は、設定の置き場所もURLで開けてしまう
            self.assertTrue((BEFORE / name).exists())
            self.assertEqual(call(None, path=f"/rink-private/{name}", port=9443, method="GET")[1].strip(), "")


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8099), Recaptcha)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    result = unittest.main(exit=False, verbosity=2).result
    for test, trace in (result.failures + result.errors)[:9]:
        print("::error::" + f"{test}\n{trace[-1500:]}".replace("%", "%25").replace("\n", "%0A"))
    if not result.wasSuccessful():
        sys.exit(1)
    for test, reason in result.skipped:
        print(f"::warning::{test} は確かめられませんでした（{reason}）")
    print(f"::notice::フォームの受付: {result.testsRun - len(result.skipped)}項目の試験がすべて通りました")
