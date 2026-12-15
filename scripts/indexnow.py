#!/usr/bin/env python3
"""公開後に sitemap.xml の URL を IndexNow（Bing など）へ通知する。標準ライブラリだけで動く。

    python scripts/indexnow.py https://walk.terasu.jpn.com
"""
import json
import re
import sys
import urllib.request

KEY = "1a4c09a43e8378804c68d5b5aae3ca9b"  # static/1a4c09a43e8378804c68d5b5aae3ca9b.txt と同じ値


def main(base):
    base = base.rstrip("/")
    xml = urllib.request.urlopen(f"{base}/sitemap.xml", timeout=30).read().decode("utf-8")
    urls = re.findall(r"<loc>(.*?)</loc>", xml)[:10000]
    host = re.sub(r"^https?://", "", base).split("/")[0]
    body = json.dumps({"host": host, "key": KEY, "keyLocation": f"{base}/{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print(f"IndexNow: {r.status} ({len(urls)} URL)")


if __name__ == "__main__":
    main(sys.argv[1])
