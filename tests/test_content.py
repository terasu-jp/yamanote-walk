"""記事の品質チェック。自動生成した記事（auto: yes）が薄い・重複・出典なしのまま公開されるのを防ぐ。

ここで落ちた記事は公開しない。基準をゆるめて通すのではなく、記事を直すか取り下げること。
"""
import datetime as dt
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_CHARS = 2500      # 本文（タグを除いた文字数）の下限
MIN_H2 = 3            # 見出しの数の下限
MIN_SOURCES = 2       # 出典の数の下限
MAX_SIMILARITY = 0.35  # ほかの記事との文字3-gramの重なり（Jaccard）の上限
REQUIRED = ["slug", "nav", "title", "h1", "description", "category", "published", "checked", "sources"]


def text_of(html):
    return "".join(re.sub(r"<[^>]+>", "", html).split())


def grams(s, n=3):
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def load():
    arts = []
    for f in sorted((ROOT / "content").glob("*.html")):
        head, body = f.read_text(encoding="utf-8").split("\n---\n", 1)
        meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
        arts.append((f.name, meta, body))
    return arts


MAP_REQUIRED_FROM = dt.date(2026, 12, 16)  # この日以降に公開する auto 記事は、歩くルートの地図が必須


def walk_hash(w):
    import hashlib
    core = {k: w.get(k) for k in ("waypoints", "via", "loop")}
    return hashlib.sha1(json.dumps(core, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


class ContentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arts = load()
        cls.cats = {c["slug"] for c in json.loads((ROOT / "data" / "categories.json").read_text(encoding="utf-8"))}
        cls.auto = [a for a in cls.arts if a[1].get("auto") == "yes"]

    def test_unique_slug_title_description(self):
        for key in ("slug", "title", "description"):
            vals = [m.get(key) for _, m, _ in self.arts]
            dup = {v for v in vals if vals.count(v) > 1}
            self.assertEqual(dup, set(), key)

    def test_slug_format(self):
        for name, m, _ in self.arts:
            self.assertRegex(m["slug"], r"^[a-z0-9]+(-[a-z0-9]+)*$", name)

    def test_category_exists(self):
        for name, m, _ in self.arts:
            self.assertIn(m.get("category", "yamanote"), self.cats, name)

    def test_auto_articles(self):
        today = dt.date.today() + dt.timedelta(days=1)
        for name, m, body in self.auto:
            with self.subTest(name):
                for k in REQUIRED:
                    self.assertTrue(m.get(k), f"{name}: {k} がない")
                self.assertLessEqual(dt.date.fromisoformat(m["checked"]), today)
                self.assertTrue(20 <= len(m["title"]) <= 60, f"title の長さ {len(m['title'])}")
                self.assertTrue(60 <= len(m["description"]) <= 160, f"description の長さ {len(m['description'])}")
                self.assertGreaterEqual(len(text_of(body)), MIN_CHARS)
                self.assertGreaterEqual(body.count("<h2"), MIN_H2)
                srcs = [x for x in m["sources"].split(";;") if "|" in x]
                self.assertGreaterEqual(len(srcs), MIN_SOURCES)
                for x in srcs:
                    self.assertRegex(x.split("|", 1)[1].strip(), r"^https://")
                for bad in ("{{", "TODO", "lorem", "〇〇", "XX"):
                    self.assertNotIn(bad, body)

    def test_walk_maps(self):
        """地図の地点（data/walks）があれば、その地点で作ったルート（data/routes）がそろっていること。"""
        for f in sorted((ROOT / "data" / "walks").glob("*.json")):
            with self.subTest(f.name):
                w = json.loads(f.read_text(encoding="utf-8"))
                self.assertGreaterEqual(len(w["waypoints"]), 2)
                for p in w["waypoints"]:
                    self.assertTrue(p.get("name"))
                    self.assertTrue(35.0 < p["lat"] < 36.2 and 139.0 < p["lng"] < 140.3, p)
                r = ROOT / "data" / "routes" / f.name
                self.assertTrue(r.exists(), f"{f.stem}: ルートがまだない（routes.yml の完了を待つ）")
                self.assertEqual(json.loads(r.read_text(encoding="utf-8"))["hash"], walk_hash(w),
                                 f"{f.stem}: 地点を変えたあとのルートがまだない")
        for name, m, _ in self.auto:
            if dt.date.fromisoformat(m["published"]) >= MAP_REQUIRED_FROM:
                with self.subTest(name):
                    self.assertTrue((ROOT / "data" / "walks" / f'{m["slug"]}.json').exists(), f"{name}: 地図の地点がない")

    def test_photos_spec(self):
        for f in sorted((ROOT / "data" / "photos").glob("*.json")):
            if f.name.startswith("_"):
                continue
            with self.subTest(f.name):
                for p in json.loads(f.read_text(encoding="utf-8")):
                    self.assertTrue(p["file"].startswith("File:"), p)
                    self.assertTrue(p.get("caption") and p.get("at"), p)

    def test_kukan_details(self):
        """くわしい区間ページ（content/kukan）の形・出典・地図がそろっていること。"""
        kukan_min = 1000  # 共通部分（距離・時間・FAQ など）のほかに書く、その区間だけの本文の下限
        slugs = [s["slug"] for s in json.loads((ROOT / "data" / "stations.json").read_text(encoding="utf-8"))]
        pairs = {f"{a}-{b}" for a, b in zip(slugs, slugs[1:] + slugs[:1])}
        seen = {m[k] for _, m, _ in self.arts for k in ("title", "description")}
        for f in sorted((ROOT / "content" / "kukan").glob("*.html")):
            with self.subTest(f.name):
                self.assertIn(f.stem, pairs)
                head, body = f.read_text(encoding="utf-8").split("\n---\n", 1)
                m = dict(line.split(": ", 1) for line in head.strip().splitlines())
                self.assertTrue(20 <= len(m["title"]) <= 60, len(m["title"]))
                self.assertTrue(60 <= len(m["description"]) <= 160, len(m["description"]))
                for k in ("title", "description"):
                    self.assertNotIn(m[k], seen)
                    seen.add(m[k])
                self.assertLessEqual(dt.date.fromisoformat(m["checked"]), dt.date.today() + dt.timedelta(days=1))
                self.assertGreaterEqual(len(text_of(body)), kukan_min)
                self.assertGreaterEqual(body.count("<h2"), MIN_H2)
                srcs = m["sources"].split(";;")
                self.assertGreaterEqual(len(srcs), MIN_SOURCES)
                for x in srcs:
                    self.assertRegex(x.split("|", 1)[1].strip(), r"^https://")
                maps = re.findall(r"\{\{walk:([a-z0-9-]+)\}\}", body)
                self.assertIn(m["walk"], maps)
                for w in maps:
                    self.assertTrue((ROOT / "data" / "walks" / f"{w}.json").exists(), w)
                km = json.loads((ROOT / "data" / "routes" / f'{m["walk"]}.json').read_text(encoding="utf-8"))["distance_m"] / 1000
                self.assertIn(f"{km:.1f}km", m["title"])

    def test_not_too_similar(self):
        g = {name: grams(text_of(body)) for name, _, body in self.arts}
        for name, _, _ in self.auto:
            for other in g:
                if other == name:
                    continue
                a, b = g[name], g[other]
                sim = len(a & b) / max(1, len(a | b))
                self.assertLess(sim, MAX_SIMILARITY, f"{name} と {other} が似すぎ ({sim:.2f})")


if __name__ == "__main__":
    unittest.main()
