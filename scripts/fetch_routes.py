"""歩くルート（道のり）を OpenStreetMap の徒歩ルート検索で作り、data/routes/ に保存する。

GitHub Actions（routes.yml）で動かす。作業用のコンテナからは外部の地図サービスに届かないため。
- 区間ページ: data/stations.json の隣り合う駅どうし（30本）
- 記事: data/walks/{slug}.json の waypoints（地図に番号で出す地点）と via（ルートを通すだけの地点）

経路は FOSSGIS が公開している OSRM の徒歩プロファイル（routing.openstreetmap.de）を使う。
データは © OpenStreetMap contributors（ODbL）。地図に出典を必ず表示する。
waypoints が変わっていなければ取り直さない（hash で判定）。各地点の近くにある地名も
Nominatim の逆ジオコーディングで記録し、座標の置き間違いを人が確かめられるようにする。
"""
import hashlib
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "routes"
UA = "walk.terasu.jpn.com route builder (https://walk.terasu.jpn.com/about/)"
ROUTER = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/"
NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
CTX_VERSION = 1  # 背景の描き方（取る地物）を変えたら上げる


LOG = []
T0 = time.time()
BUDGET = 20 * 60  # 1回の実行で使う時間の上限（秒）。残りは次の実行で取る


def log(msg):
    line = f"[{time.time() - T0:6.0f}s] {msg}"
    print(line, flush=True)
    LOG.append(line)
    (OUT / "_log.txt").write_text("\n".join(LOG) + "\n", encoding="utf-8")


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001 ネットワークの一時的な失敗はやり直す
            if attempt == 2:
                raise
            log(f"retry {url[:70]} {e}")
            time.sleep(3 * (attempt + 1))


def simplify(pts, tol):
    """Douglas-Peucker で点を間引く（tol は度）。"""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (y1, x1), (y2, x2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        n = math.hypot(dx, dy)
        best, idx = 0, None
        for i in range(a + 1, b):
            y, x = pts[i]
            if n == 0:  # 一周コースなど、両端が同じ点のときは点からの距離で測る
                d = math.hypot(x - x1, y - y1)
            else:
                d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / n
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def fetch_context(line):
    """ルートのまわりの川・堀・公園・線路・大きな道を取り、イラスト地図の背景にする。"""
    lats, lngs = [p[0] for p in line], [p[1] for p in line]
    pad_lat = max(0.003, (max(lats) - min(lats)) * 0.25)
    pad_lng = max(0.004, (max(lngs) - min(lngs)) * 0.25)
    s, n = min(lats) - pad_lat, max(lats) + pad_lat
    w, e = min(lngs) - pad_lng, max(lngs) + pad_lng
    bb = f"{s:.5f},{w:.5f},{n:.5f},{e:.5f}"
    q = f"""[out:json][timeout:90];
(
  way["natural"="water"]({bb});
  relation["natural"="water"]({bb});
  way["waterway"~"^(river|canal)$"]({bb});
  way["leisure"~"^(park|garden)$"]({bb});
  relation["leisure"~"^(park|garden)$"]({bb});
  way["landuse"~"^(grass|forest|cemetery)$"]({bb});
  way["natural"="wood"]({bb});
  way["railway"="rail"]["service"!~"."]({bb});
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"]({bb});
);
out geom;"""
    data = urllib.parse.urlencode({"data": q}).encode()
    for attempt in range(6):  # 混んでいると 502/504 が出るので、サーバーを替えながら待ってやり直す
        url = OVERPASS[attempt % len(OVERPASS)]
        req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=100) as r:
                els = json.load(r)["elements"]
            break
        except Exception as ex:  # noqa: BLE001
            if attempt == 5:
                raise
            log(f"overpass retry {url.split('/')[2]} {ex}")
            time.sleep(8 * (attempt + 1))
    ctx = {"bbox": [round(s, 5), round(w, 5), round(n, 5), round(e, 5)],
           "water": [], "river": [], "green": [], "rail": [], "road": [], "road_major": []}

    def pts_of(geom):
        return simplify([(round(g["lat"], 5), round(g["lon"], 5)) for g in geom], 0.00004)

    for el in els:
        t = el.get("tags", {})
        if el["type"] == "relation":
            geoms = [m["geometry"] for m in el.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
        else:
            geoms = [el.get("geometry", [])]
        for g in geoms:
            if len(g) < 2:
                continue
            closed = g[0] == g[-1]
            if t.get("natural") == "water":
                kind = "water" if closed else None
            elif t.get("waterway"):
                kind = "river"
            elif t.get("leisure") or t.get("landuse") or t.get("natural") == "wood":
                kind = "green" if closed else None
            elif t.get("railway"):
                kind = "rail"
            elif t.get("highway") in ("motorway", "trunk", "primary"):
                kind = "road_major"
            else:
                kind = "road"
            if kind:
                p = pts_of(g)
                if len(p) >= 2:
                    ctx[kind].append([list(x) for x in p])
    return ctx


def walks():
    st = json.loads((ROOT / "data" / "stations.json").read_text(encoding="utf-8"))
    for i, a in enumerate(st):
        b = st[(i + 1) % len(st)]
        yield f"kukan-{a['slug']}-{b['slug']}", {
            "waypoints": [{"name": a["name"] + "駅", "lat": a["lat"], "lng": a["lng"]},
                          {"name": b["name"] + "駅", "lat": b["lat"], "lng": b["lng"]}]}
    for f in sorted((ROOT / "data" / "walks").glob("*.json")):
        yield f.stem, json.loads(f.read_text(encoding="utf-8"))


def route_points(w):
    """ルート検索に渡す点の並び。via は after（何番目の waypoint のあとか）の位置に入る。"""
    pts = []
    vias = w.get("via", [])
    for i, p in enumerate(w["waypoints"]):
        pts.append(p)
        pts += [v for v in vias if v.get("after") == i + 1]
    if w.get("loop"):
        pts.append(w["waypoints"][0])
    return pts


def walk_hash(w):
    core = {k: w.get(k) for k in ("waypoints", "via", "loop")}  # 説明文やキャプションの変更では取り直さない
    return hashlib.sha1(json.dumps(core, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    changed = 0
    for key, w in walks():
        h = walk_hash(w)
        f = OUT / f"{key}.json"
        if f.exists():
            old = json.loads(f.read_text(encoding="utf-8"))
            if old.get("hash") == h and old.get("ctx_version") == CTX_VERSION:
                continue
        if time.time() - T0 > BUDGET:
            log("time budget reached; the rest will be fetched next run")
            break
        try:
            fetch_one(key, w, h, f)
            changed += 1
        except Exception as e:  # noqa: BLE001 1本の失敗で全体を止めない
            log(f"{key}: failed {e}")
    log(f"updated {changed} routes")


def fetch_one(key, w, h, f):
    if True:
        pts = route_points(w)
        coords = ";".join(f"{p['lng']:.6f},{p['lat']:.6f}" for p in pts)
        r = get_json(ROUTER + coords + "?overview=full&geometries=geojson&steps=true")
        if r.get("code") != "Ok":
            raise RuntimeError(f"route code {r.get('code')}")
        rt = r["routes"][0]
        line = [(round(lat, 5), round(lng, 5)) for lng, lat in rt["geometry"]["coordinates"]]
        line = simplify(line, 0.00003)
        streets = []
        for leg in rt["legs"]:
            for s in leg["steps"]:
                nm = s.get("name") or ""
                if nm and (not streets or streets[-1] != nm):
                    streets.append(nm)
        check = []
        for p in w["waypoints"]:
            q = urllib.parse.urlencode({"format": "jsonv2", "lat": p["lat"], "lon": p["lng"], "zoom": 18})
            try:
                near = get_json(f"{NOMINATIM}?{q}").get("display_name", "")
            except Exception as e:  # noqa: BLE001
                near = f"(取得できず: {e})"
            check.append({"name": p["name"], "near": near})
            time.sleep(1.1)  # Nominatim の利用規約（1秒に1回まで）
        ctx = fetch_context(line)
        time.sleep(2)
        data = {"hash": h, "ctx_version": CTX_VERSION, "context": ctx, "distance_m": round(rt["distance"]), "points": [list(p) for p in line],
                "streets": streets, "waypoint_check": check,
                "source": "OpenStreetMap contributors (ODbL) / FOSSGIS OSRM foot routing"}
        f.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        log(f"{key}: {data['distance_m']} m, {len(line)} pts")
        time.sleep(1)


if __name__ == "__main__":
    main()
