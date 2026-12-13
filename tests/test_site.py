"""生成したサイトの基本を確かめる。公開前に毎回走る。"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run([sys.executable, str(ROOT / "build.py"), "--base-url", "https://example.com"], check=True)

    def test_segment_pages(self):
        self.assertEqual(len(list((DIST / "kukan").glob("*/index.html"))), 30)

    def test_internal_links(self):
        bad = []
        for f in DIST.rglob("*.html"):
            for href in re.findall(r'href="(/[^"#]*)"', f.read_text(encoding="utf-8")):
                p = DIST / href.lstrip("/")
                if not (p.is_file() or (p / "index.html").is_file()):
                    bad.append(f"{f.relative_to(DIST)} -> {href}")
        self.assertEqual(bad, [])

    def test_no_placeholders(self):
        for f in DIST.rglob("*.html"):
            self.assertNotIn("{{", f.read_text(encoding="utf-8"), f)

    def test_sitemap(self):
        xml = (DIST / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://example.com/kukan/osaki-shinagawa/", xml)
        self.assertNotIn("404", xml)


if __name__ == "__main__":
    unittest.main()
