"""歩く道のりを、イラスト風の地図（インラインSVG）に描く。

データは data/routes/{key}.json（scripts/fetch_routes.py が GitHub Actions で作る）。
背景の川・堀・公園・線路・大きな道と、歩く道のり、番号つきの地点を、サイト共通の色で描く。
画像を外から読み込まないので、表示が速く、どのページでも同じ見た目になる。
"""
import html
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
W = 640
PAD = 26

COL = {
    "bg": "#fbf6ea", "frame": "#e6dcc4", "green": "#d5ebbd", "green_edge": "#bfdca0",
    "water": "#bfe1f0", "river": "#a9d6ea", "road_edge": "#e6dccb", "road": "#ffffff",
    "rail": "#7d8590", "route_glow": "#ffffff", "route": "#e8572a", "pin": "#1f5a2e",
    "pin_text": "#ffffff", "label": "#14261a", "muted": "#7a7466",
}


def load_route(key):
    f = ROOT / "data" / "routes" / f"{key}.json"
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def nice_scale(meters):
    for m in (100, 200, 250, 500, 1000, 2000, 5000):
        if m >= meters:
            return m
    return 10000


def render(route, waypoints, label_pins=False, title="歩く道のりの地図"):
    pts = route["points"]
    lats = [p[0] for p in pts] + [w["lat"] for w in waypoints]
    lngs = [p[1] for p in pts] + [w["lng"] for w in waypoints]
    lat0 = (max(lats) + min(lats)) / 2
    kx = math.cos(math.radians(lat0))
    # 地図の範囲: 道のりに余白をつけ、縦横比を 0.62〜0.95 におさめる
    x0, x1 = min(lngs) * kx, max(lngs) * kx
    y0, y1 = -max(lats), -min(lats)
    span = max(x1 - x0, y1 - y0, 0.004)
    mx, my = span * 0.14, span * 0.14
    x0, x1, y0, y1 = x0 - mx, x1 + mx, y0 - my, y1 + my
    ratio = (y1 - y0) / (x1 - x0)
    if ratio < 0.62:
        grow = ((x1 - x0) * 0.62 - (y1 - y0)) / 2
        y0, y1 = y0 - grow, y1 + grow
    elif ratio > 0.95:
        grow = ((y1 - y0) / 0.95 - (x1 - x0)) / 2
        x0, x1 = x0 - grow, x1 + grow
    sc = (W - 2 * PAD) / (x1 - x0)
    H = round((y1 - y0) * sc + 2 * PAD)

    def xy(lat, lng):
        return (lng * kx - x0) * sc + PAD, (-lat - y0) * sc + PAD

    def path(line, close=False):
        out = []
        for i, (la, ln) in enumerate(line):
            x, y = xy(la, ln)
            out.append(f"{'M' if i == 0 else 'L'}{x:.1f} {y:.1f}")
        return "".join(out) + ("Z" if close else "")

    ctx = route.get("context", {})
    g = []
    g.append(f'<rect width="{W}" height="{H}" rx="18" fill="{COL["bg"]}"/>')
    g.append('<g clip-path="url(#c)">')
    if ctx.get("green"):
        g.append(f'<path d="{"".join(path(l, True) for l in ctx["green"])}" fill="{COL["green"]}" '
                 f'stroke="{COL["green_edge"]}" stroke-width="1"/>')
    if ctx.get("water"):
        g.append(f'<path d="{"".join(path(l, True) for l in ctx["water"])}" fill="{COL["water"]}" fill-rule="evenodd"/>')
    if ctx.get("river"):
        g.append(f'<path d="{"".join(path(l) for l in ctx["river"])}" fill="none" stroke="{COL["river"]}" '
                 'stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>')
    roads = ctx.get("road", [])
    major = ctx.get("road_major", [])
    for lines, w in ((roads, 3.2), (major, 5.5)):
        if lines:
            d = "".join(path(l) for l in lines)
            g.append(f'<path d="{d}" fill="none" stroke="{COL["road_edge"]}" stroke-width="{w + 2}" stroke-linecap="round" stroke-linejoin="round"/>')
            g.append(f'<path d="{d}" fill="none" stroke="{COL["road"]}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
    if ctx.get("rail"):
        d = "".join(path(l) for l in ctx["rail"])
        g.append(f'<g opacity=".55"><path d="{d}" fill="none" stroke="{COL["rail"]}" stroke-width="2.6"/>'
                 f'<path d="{d}" fill="none" stroke="#ffffff" stroke-width="1.1" stroke-dasharray="6 6"/></g>')
    rd = path(pts)
    g.append(f'<path d="{rd}" fill="none" stroke="{COL["route_glow"]}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round" opacity=".9"/>')
    g.append(f'<path d="{rd}" fill="none" stroke="{COL["route"]}" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>')
    g.append('</g>')
    # 番号つきの地点
    for i, w in enumerate(waypoints):
        x, y = xy(w["lat"], w["lng"])
        g.append(f'<g class="pin"><circle cx="{x:.1f}" cy="{y:.1f}" r="12.5" fill="{COL["pin"]}" stroke="#fff" stroke-width="3"/>'
                 f'<text x="{x:.1f}" y="{y + 4.6:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="{COL["pin_text"]}">{i + 1}</text></g>')
        if label_pins:
            anchor = "start" if x < W * 0.7 else "end"
            dx = 17 if anchor == "start" else -17
            g.append(f'<text x="{x + dx:.1f}" y="{y + 5:.1f}" text-anchor="{anchor}" font-size="14" font-weight="700" '
                     f'fill="{COL["label"]}" stroke="{COL["bg"]}" stroke-width="4" paint-order="stroke">{html.escape(w["name"])}</text>')
    # 方位と縮尺
    nx, ny = W - PAD - 14, PAD + 22
    g.append(f'<g fill="{COL["label"]}"><path d="M{nx} {ny - 18}L{nx + 8} {ny + 4}L{nx} {ny - 1}L{nx - 8} {ny + 4}Z"/>'
             f'<text x="{nx}" y="{ny + 20}" text-anchor="middle" font-size="12" font-weight="700">N</text></g>')
    m_per_px = 1 / sc * 111320
    bar_m = nice_scale(m_per_px * 90)
    bar_px = bar_m / m_per_px
    bx, by = PAD + 4, H - PAD + 4
    g.append(f'<g><path d="M{bx} {by - 5}V{by}H{bx + bar_px:.1f}V{by - 5}" fill="none" stroke="{COL["label"]}" stroke-width="2"/>'
             f'<text x="{bx + bar_px + 6:.1f}" y="{by + 1}" font-size="11" fill="{COL["label"]}">'
             f'{bar_m if bar_m < 1000 else bar_m // 1000}{"m" if bar_m < 1000 else "km"}</text></g>')
    g.append(f'<text x="{W - PAD}" y="{H - 9}" text-anchor="end" font-size="10" fill="{COL["muted"]}">'
             '地図データ © OpenStreetMap contributors</text>')
    defs = f'<defs><clipPath id="c"><rect x="6" y="6" width="{W - 12}" height="{H - 12}" rx="14"/></clipPath></defs>'
    return (f'<svg class="walkmap" viewBox="0 0 {W} {H}" role="img" aria-label="{html.escape(title)}" '
            f'xmlns="http://www.w3.org/2000/svg" font-family="Hiragino Sans,Noto Sans JP,Yu Gothic UI,Meiryo,sans-serif">{defs}{"".join(g)}'
            f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18" fill="none" stroke="{COL["frame"]}" stroke-width="2"/></svg>')


def figure(key, waypoints, caption, label_pins=False, show_list=True):
    """地図と番号の説明をまとめた HTML。ルートのデータがまだ無ければ空文字を返す。"""
    route = load_route(key)
    if not route:
        return ""
    svg = render(route, waypoints, label_pins=label_pins, title=caption)
    km = route["distance_m"] / 1000
    lis = "".join(f"<li>{html.escape(w['name'])}</li>" for w in waypoints) if show_list else ""
    legend = f'<ol class="walkmap-list">{lis}</ol>' if lis else ""
    return (f'<figure class="walkmap-fig">{svg}<figcaption>{html.escape(caption)}'
            f'（地図上の道のり 約{km:.1f}km）</figcaption>{legend}</figure>')
