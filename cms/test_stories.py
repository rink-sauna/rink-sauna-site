"""Offline checks. No real customer information or credentials are needed."""
import io
import json
import re
from pathlib import Path
import tempfile
import unittest
import urllib.parse

import build


def example():
    photo = dict(url="https://images.microcms-assets.io/assets/example/test/photo.jpg", width=1000, height=800)
    return dict(id="fixture", title="検証用の設置事例", lead="テスト用の紹介文", area=["山梨県"],
                audience=["施設・事業"], model="R245", heater="テスト熱源", cover=photo, gallery=[photo],
                publishedAt="2026-01-01T22:00:00Z", approved=True, captions="検証用の写真",
                installation="設置の工夫を記載", background="設置のきっかけ", voice="掲載許可のある感想")


def catalog(text):
    return json.loads(re.search(r'id="stories-data">(.*?)</script>', text, re.S)[1])


class TestStories(unittest.TestCase):
    def test_fetch(self):
        class Fake:
            def open(self, request, **kwargs):
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
                offset = int(query["offset"][0])
                if set(query) != {"limit", "offset", "orders", "fields"} or offset not in (0, 50):
                    raise ValueError("Unexpected arguments")
                if "caseRef" in query["fields"][0]:
                    raise ValueError("Private tracking ID requested")
                contents = [{"id": str(i)} for i in range(offset, min(51, offset+50))]
                return io.BytesIO(json.dumps(dict(contents=contents, totalCount=51, offset=offset)).encode())
        self.assertEqual(51, len(build.fetch_published("example", "example", Fake())))
        with self.assertRaises(ValueError):
            build.fetch_published("other.example/", "example", Fake())

    def test_only_public(self):
        row = example()
        original = build.ROOT / "site/stories/index.html"
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "result"
            rows = [dict(row, id="draft", publishedAt=None),
                    dict(row, id="future", publishedAt="2099-04-01T00:00:00Z"),
                    dict(row, id="unchecked", approved=False),
                    dict(row, id="unconfirmed", approved=None)]
            self.assertEqual(0, build.build(out, rows))
            self.assertEqual(original.read_bytes(), (out / "site/stories/index.html").read_bytes())
            self.assertEqual([], list(out.glob("site/news/cms-*")))
            self.assertFalse((out / "cms").exists())
            self.assertFalse((out / ".github").exists())

    def test_cards_and_detail(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "result"
            a = example()
            b = dict(a, id="private", area=["非公開"], audience=["ご自宅・別荘"],
                     title='家の庭</script><script>alert(1)</script>', caseRef="INTERNAL_ONLY")
            self.assertEqual(2, build.build(out, [a, b]))
            s = (out / "site/stories/index.html").read_text("utf-8")
            items = catalog(s)
            archive = catalog((build.ROOT / "site/stories/index.html").read_text("utf-8"))
            self.assertEqual(items[2:], archive)
            self.assertIn("R245", items[0]["search"])
            self.assertIn('<option value="山梨県">', s)
            self.assertIn("".join(item["html"] for item in items[:12]), s)
            self.assertEqual(("private", "unknown"), (items[1]["audience"], items[1]["area"]))
            self.assertNotIn("<script>alert", s)
            self.assertNotIn("INTERNAL_ONLY", s)
            for item in items[:2]:
                detail = (out / "site/stories" / item["url"]).read_text("utf-8")
                self.assertIn("2026.01.02", detail)
                self.assertNotIn("<script>alert", detail)
                self.assertNotIn("INTERNAL_ONLY", detail)
                self.assertNotIn("長崎県", detail)
                self.assertIn("audience="+item["audience"]+"#case-studies", detail)
                self.assertIn("お客様の声", detail)
                self.assertEqual(detail.count('id="article-section-1"'), 1)

    def test_unpublish(self):
        fields = {f["fieldId"]: f for f in build.SCHEMA["apiFields"]}
        self.assertEqual(set(fields) - {"caseRef"}, set(build.PUBLIC_FIELDS.split(",")) - {"id", "publishedAt"})
        self.assertTrue(fields["caseRef"]["isUnique"])
        self.assertFalse(fields["approved"]["initialValue"])
        self.assertEqual(set(build.AUDIENCES), set(build.CHOICES["audience"]))
        with tempfile.TemporaryDirectory() as d:
            first, second = Path(d) / "one", Path(d) / "two"
            self.assertEqual(1, build.build(first, [example()]))
            self.assertTrue((first / "site/news/cms-fixture/index.html").is_file())
            self.assertEqual(0, build.build(second, []))
            self.assertFalse((second / "site/news/cms-fixture").exists())
            self.assertEqual((build.ROOT / "site/stories/index.html").read_bytes(),
                             (second / "site/stories/index.html").read_bytes())

    def test_invalid_data(self):
        shell = (build.ROOT / "site/news/1901/index.html").read_text("utf-8")
        for v in ({"id": "../oops"}, {"area":["番地"]}, {"cover":{"url":"https://example.org/a"}},
                  {"audience":["other"]}, {"captions":"one\ntwo"}):
            with self.assertRaises(ValueError):
                build.render(dict(example(), **v), shell, None)


if __name__ == "__main__":
    unittest.main()
