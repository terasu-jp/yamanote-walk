"""記事に使う写真の情報（画像URL・撮影者・ライセンス）を Wikimedia Commons から取り、data/photos/_meta.json に保存する。

GitHub Actions（routes.yml）で動かす。data/photos/{slug}.json に書いたファイル名だけを調べる。
自由に使えるライセンス（CC0・CC BY・CC BY-SA・パブリックドメイン）以外は記録せず、ページにも出さない。
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "photos"
META = DIR / "_meta.json"
UA = "walk.terasu.jpn.com photo credits (https://walk.terasu.jpn.com/about/)"
API = "https://commons.wikimedia.org/w/api.php"
OK_LICENSE = re.compile(r"^(CC0|CC BY(-SA)? \d(\.\d)?|Public domain|PD.*)", re.I)


def text(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def main():
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    want = set()
    for f in sorted(DIR.glob("*.json")):
        if f.name.startswith("_"):
            continue
        want |= {p["file"] for p in json.loads(f.read_text(encoding="utf-8"))}
    todo = sorted(w for w in want if w not in meta)
    for i in range(0, len(todo), 20):
        batch = todo[i:i + 20]
        q = urllib.parse.urlencode({"action": "query", "format": "json", "prop": "imageinfo", "titles": "|".join(batch),
                                    "iiprop": "url|size|extmetadata", "iiurlwidth": 960})
        req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            pages = json.load(r)["query"]["pages"].values()
        for p in pages:
            title = p.get("title")
            if not p.get("imageinfo"):
                meta[title] = {"ok": False, "reason": "not found"}
                continue
            ii = p["imageinfo"][0]
            em = ii.get("extmetadata", {})
            lic = text(em.get("LicenseShortName", {}).get("value"))
            meta[title] = {
                "ok": bool(OK_LICENSE.match(lic)),
                "thumb": ii.get("thumburl"), "w": ii.get("thumbwidth"), "h": ii.get("thumbheight"),
                "page": ii.get("descriptionurl"),
                "artist": text(em.get("Artist", {}).get("value"))[:80],
                "license": lic, "license_url": em.get("LicenseUrl", {}).get("value", ""),
                "desc": text(em.get("ImageDescription", {}).get("value"))[:300],
                "date": text(em.get("DateTimeOriginal", {}).get("value"))[:40],
            }
            print(title, meta[title]["ok"], lic)
        time.sleep(1)
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
