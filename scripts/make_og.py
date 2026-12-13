#!/usr/bin/env python3
"""共有用画像（static/og.png）とアイコン（static/apple-touch-icon.png）を作る。要 Pillow と日本語フォント。
例: python3 scripts/make_og.py /usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"""
import json
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"
cfg = json.loads((ROOT / "site.config.json").read_text(encoding="utf-8"))
st = json.loads((ROOT / "data" / "stations.json").read_text(encoding="utf-8"))
W, H = 1200, 630
GREEN, INK, DEEP, ACC = (154, 205, 50), (16, 36, 15), (31, 90, 46), (232, 87, 42)
im = Image.new("RGB", (W, H), GREEN)
d = ImageDraw.Draw(im)
f = lambda s: ImageFont.truetype(FONT, s)
d.text((70, 110), "山手線一周", font=f(110), fill=INK)
d.text((70, 240), "ウォーキング", font=f(110), fill=INK)
d.text((74, 400), "距離・時間・ルート・トイレ", font=f(40), fill=INK)
d.text((74, 455), "30区間の歩き方ガイド", font=f(40), fill=INK)
d.text((74, 545), cfg["default_base_url"].split("//", 1)[1], font=f(26), fill=DEEP)
kx = math.cos(math.radians(35.681))
pts = [((s["lng"] - 139.74) * kx, 35.681 - s["lat"]) for s in st]
xs, ys = [p[0] for p in pts], [p[1] for p in pts]
sc = 440 / max(max(xs) - min(xs), max(ys) - min(ys))
cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
xy = [((p[0] - cx) * sc + 940, (p[1] - cy) * sc + 315) for p in pts]
d.line(xy + [xy[0]], fill=INK, width=16, joint="curve")
for x, y in xy:
    d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=(255, 255, 255), outline=INK, width=3)
x, y = xy[0]
d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=ACC)
im.save(ROOT / "static" / "og.png")
ic = Image.new("RGB", (180, 180), GREEN)
di = ImageDraw.Draw(ic)
di.ellipse([40, 40, 140, 140], outline=INK, width=22)
di.ellipse([78, 22, 102, 46], fill=ACC)
ic.save(ROOT / "static" / "apple-touch-icon.png")
print("wrote og.png and apple-touch-icon.png")
