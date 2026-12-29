#!/usr/bin/env python3
"""山手線一周ウォークの静的サイトを dist/ に生成する。標準ライブラリだけで動く。

    python build.py [--base-url https://example.com]

data/stations.json（30駅と区間の情報）と content/*.html（記事）から、全ページを毎回作り直す。
"""
import argparse
import datetime as dt
import html
import json
import math
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote, urlparse

import walkmap

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
JST = dt.timezone(dt.timedelta(hours=9))
esc = html.escape


def strip_tags(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def jdate(s):
    d = dt.date.fromisoformat(s[:10])
    return f"{d.year}年{d.month}月{d.day}日"


def fmt_min(m):
    m = int(round(m))
    h, r = divmod(m, 60)
    if not h:
        return f"{r}分"
    return f"{h}時間{r}分" if r else f"{h}時間"


def fmt_clock(minutes_from_midnight):
    m = int(round(minutes_from_midnight / 10.0)) * 10
    return f"{m // 60}時{m % 60:02d}分" if m % 60 else f"{m // 60}時"


class Site:
    def __init__(self, base_url):
        self.cfg = json.loads((ROOT / "site.config.json").read_text(encoding="utf-8"))
        self.base_url = (base_url or os.environ.get("SITE_BASE_URL") or self.cfg["default_base_url"]).rstrip("/")
        self.base = urlparse(self.base_url).path.rstrip("/")
        self.st = json.loads((ROOT / "data" / "stations.json").read_text(encoding="utf-8"))
        self.n = len(self.st)
        self.factor = self.cfg["walk_factor"]
        self.total_km = round(sum(s["km_next"] for s in self.st), 1)
        self.today = dt.datetime.now(JST).date()
        self.pages = []
        self.cats = json.loads((ROOT / "data" / "categories.json").read_text(encoding="utf-8"))
        self.cat = {c["slug"]: c for c in self.cats}
        self.kukan = self.load_kukan()
        self.walks_km = [self.walk_km(i) for i in range(self.n)]
        self.walk_total = sum(self.walks_km)
        self.articles = self.load_articles()
        self.art = {a["slug"]: a for a in self.articles}

    # ---------- データの計算 ----------
    def load_kukan(self):
        """content/kukan/{a}-{b}.html があれば、その区間ページの「ルート・注意・寄り道・休憩」をくわしい本文に差し替える。

        メタ情報の walk は、主な道順の地図（data/walks）の名前。歩く距離をその地図の道のりにそろえる。
        """
        out = {}
        for f in sorted((ROOT / "content" / "kukan").glob("*.html")):
            head, body = f.read_text(encoding="utf-8").split("\n---\n", 1)
            meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
            meta["body"] = body
            meta["sources_list"] = [tuple(x.strip() for x in src.split("|", 1)) for src in meta["sources"].split(";;")]
            out[f.stem] = meta
        return out

    def walk_km(self, i):
        """歩く距離（km）。道順を調べた区間は地図の道のり、ほかは営業キロからの見積もり。"""
        a, b = self.st[i], self.st[(i + 1) % self.n]
        k = self.kukan.get(f'{a["slug"]}-{b["slug"]}')
        route = walkmap.load_route(k["walk"]) if k else None
        return route["distance_m"] / 1000 if route else a["km_next"] * self.factor

    def seg(self, i):
        """内回り順で i 番目の駅から次の駅までの区間"""
        a, b = self.st[i], self.st[(i + 1) % self.n]
        km = a["km_next"]
        walk = self.walks_km[i]
        cum_before = sum(self.walks_km[:i])
        return {"i": i, "a": a, "b": b, "km": km, "walk": walk,
                "path": f'/kukan/{a["slug"]}-{b["slug"]}/',
                "min4": walk / 4 * 60, "min5": walk / 5 * 60,
                "steps": walk * 1000 / self.cfg["stride_m"],
                "kcal": 3.0 * self.cfg["weight_kg"] * (walk / 4) * 1.05,
                "cum_before": cum_before, "cum_after": cum_before + walk,
                "detail": self.kukan.get(f'{a["slug"]}-{b["slug"]}')}

    def load_articles(self):
        arts = []
        for f in sorted((ROOT / "content").glob("*.html")):
            head, body = f.read_text(encoding="utf-8").split("\n---\n", 1)
            meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
            meta["body"] = body
            meta["order"] = int(meta.get("order", 40))
            meta.setdefault("category", "yamanote")
            meta.setdefault("checked", self.cfg["facts_checked_on"])
            meta.setdefault("published", meta["checked"])
            meta["sources_list"] = [tuple(x.strip() for x in src.split("|", 1))
                                    for src in meta.get("sources", "").split(";;") if "|" in src]
            arts.append(meta)
        return sorted(arts, key=lambda a: (a["order"], a["published"], a["slug"]))

    def guides(self, category=None):
        """ガイド記事（about/privacy を除く）。category を指定するとそのカテゴリだけ"""
        return [a for a in self.articles if a["order"] < 50 and (category is None or a["category"] == category)]

    def latest(self, n, exclude_category=None):
        arts = [a for a in self.guides() if a["category"] != exclude_category]
        return sorted(arts, key=lambda a: (a["published"], a["slug"]), reverse=True)[:n]

    def last_update(self):
        """新着一覧が載るページ（トップ・サイトマップ）の更新日。記事か区間ページを最後に直した日。"""
        return max([a["checked"] for a in self.articles] + [d["checked"] for d in self.kukan.values()])

    # ---------- 共通部品 ----------
    def url(self, path):
        return f"{self.base}{path}"

    def head_tags(self):
        out = ""
        gid = self.cfg.get("ga4_measurement_id", "")
        if re.fullmatch(r"GTM-[A-Z0-9]+", gid or ""):
            out += (f'<script async src="https://www.googletagmanager.com/gtm.js?id={gid}"></script>\n'
                    "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                    "gtag('js',new Date());</script>\n")
        elif re.fullmatch(r"(G|GT)-[A-Z0-9]+", gid or ""):
            out += (f'<script async src="https://www.googletagmanager.com/gtag/js?id={gid}"></script>\n'
                    "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                    f"gtag('js',new Date());gtag('config','{gid}');</script>\n")
        ad = self.cfg.get("adsense_client", "")
        if re.fullmatch(r"ca-pub-\d{10,20}", ad or ""):
            out += (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ad}" '
                    'crossorigin="anonymous"></script>\n')
        return out

    def map_svg(self, highlight=None, links=False, size=360):
        """駅の位置をもとにした山手線の簡易路線図（インラインSVG）"""
        lat0 = 35.681
        kx = math.cos(math.radians(lat0))
        pts = [((s["lng"] - 139.74) * kx, lat0 - s["lat"]) for s in self.st]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        pad = 70
        sc = min((size - 2 * pad) / (max(xs) - min(xs)), (size - 2 * pad) / (max(ys) - min(ys)))
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        xy = [(round((p[0] - cx) * sc + size / 2, 1), round((p[1] - cy) * sc + size / 2, 1)) for p in pts]
        poly = " ".join(f"{x},{y}" for x, y in xy)
        out = [f'<svg class="loop" viewBox="0 0 {size} {size}" role="img" aria-label="山手線の路線図">',
               f'<polygon points="{poly}" class="track"/>']
        if highlight is not None:
            a, b = xy[highlight], xy[(highlight + 1) % self.n]
            out.append(f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" class="hl"/>')
        placed = []
        for i, (x, y) in enumerate(xy):
            dx, dy = x - size / 2, y - size / 2
            d = math.hypot(dx, dy) or 1
            push = 12
            while push < 60:
                tx, ty = x + dx / d * push, y + dy / d * push + 4
                if all(abs(tx - px) > 30 or abs(ty - py) > 12 for px, py in placed):
                    break
                push += 8
            placed.append((tx, ty))
            anchor = "start" if dx > 25 else "end" if dx < -25 else "middle"
            on = highlight is not None and i in (highlight, (highlight + 1) % self.n)
            label = esc(self.st[i]["name"].replace("高輪ゲートウェイ", "高輪GW"))
            dot = f'<circle cx="{x}" cy="{y}" r="{6 if on else 4}" class="{"on" if on else "dot"}"/>'
            txt = f'<text x="{round(tx,1)}" y="{round(ty,1)}" text-anchor="{anchor}" class="{"on" if on else ""}">{label}</text>'
            if push > 12:
                txt = f'<line x1="{x}" y1="{y}" x2="{round(tx,1)}" y2="{round(ty-4,1)}" class="lead"/>' + txt
            if links:
                out.append(f'<a href="{self.url(self.seg(i)["path"])}">{dot}{txt}</a>')
            else:
                out.append(dot + txt)
        out.append("</svg>")
        return "".join(out)

    def breadcrumb(self, crumbs):
        items = [("ホーム", "/")] + crumbs
        h, ld = [], []
        for i, (name, path) in enumerate(items):
            last = i == len(items) - 1
            h.append(f'<span aria-current="page">{esc(name)}</span>' if last else f'<a href="{self.url(path)}">{esc(name)}</a>')
            ld.append({"@type": "ListItem", "position": i + 1, "name": name, "item": self.base_url + path})
        script = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": ld}, ensure_ascii=False)
        return f'<nav class="crumbs" aria-label="パンくずリスト">{" › ".join(h)}</nav><script type="application/ld+json">{script}</script>'

    def page(self, path, title, description, body, crumbs=None, lastmod=None, is_home=False, index=True, scripts=""):
        cfg = self.cfg
        full_title = title if is_home else f"{title}｜{cfg['site_name']}"
        canonical = self.base_url + path
        robots = "" if index else '<meta name="robots" content="noindex,follow">\n'
        verify = "".join(f'<meta name="google-site-verification" content="{esc(v)}">\n' for v in cfg.get("google_site_verification", []))
        verify += "".join(f'<meta name="msvalidate.01" content="{esc(v)}">\n' for v in cfg.get("bing_site_verification", []))
        nav = "".join(f'<a href="{self.url(p)}">{esc(n)}</a>' for n, p in [
            ("30区間ガイド", "/kukan/"), ("距離と時間", "/kyori-jikan/"), ("ルート", "/route/"),
            ("持ち物", "/mochimono/"), ("トイレ・休憩", "/toilet/"), ("進捗チェッカー", "/checker/")])
        out = f"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
{robots}<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{'website' if is_home else 'article'}">
<meta property="og:title" content="{esc(full_title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(cfg['site_name'])}">
<meta property="og:locale" content="ja_JP">
<meta property="og:image" content="{self.base_url}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
{verify}<link rel="icon" href="{self.url('/favicon.svg')}" type="image/svg+xml">
<link rel="apple-touch-icon" href="{self.url('/apple-touch-icon.png')}">
<meta name="theme-color" content="#5a9e1b">
<link rel="stylesheet" href="{self.url('/style.css')}">
{self.head_tags()}</head>
<body>
<a class="skip" href="#main">本文へ</a>
<header class="site-header">
<div class="wrap">
<a class="brand" href="{self.url('/')}"><span class="mark" aria-hidden="true"></span>{esc(cfg['site_name'])}</a>
<nav class="gnav" aria-label="メインメニュー">{nav}</nav>
</div>
</header>
<main id="main" class="wrap">
{self.breadcrumb(crumbs) if crumbs else ''}
{body}
</main>
<footer class="site-footer">
<div class="wrap">
<p>当サイトは個人・民間が運営する非公式のガイドで、JR東日本とは関係ありません。距離はJRの営業キロをもとにした目安です。店や施設の営業時間、工事による通行止めは変わることがあるので、歩く前に地図アプリなどで確認してください。</p>
<section class="related-sites" aria-labelledby="related-sites-h">
<h2 id="related-sites-h">関連サイト</h2>
<ul>
<li><a href="https://crane.terasu.jpn.com/">クレーンゲームみっけ｜全国のクレーンゲーム店・ゲームセンター検索</a><br>近くのクレーンゲーム店を、地名・店名・現在地から探せる検索サイトです。（運営：株式会社TERASU）</li>
<li><a href="https://komamorou.terasu.jpn.com/">こまもろうマーク検索</a><br>こまもろうマーク（こども家庭庁の認定）のある塾・習い事を、地域とジャンルで探せる民間運営のサイトです。</li>
<li><a href="https://oyakata.terasu.jpn.com/">一人親方の安全教育ナビ</a><br>建設系の一人親方に必要な特別教育を診断し、全国の講習日程を探せるサイトです。</li>
<li><a href="https://www.nakamaterasu.com/">なかまテラス</a><br>技能実習・育成就労・特定技能の受け入れ先を、全国の名簿から探して比べられる情報サイトです。</li>
<li><a href="https://aokippu.terasu.jpn.com/">自転車青切符マップ</a><br>全国の自転車の重点地区・路線を地図で見られて、青切符（反則金）のルールもわかるサイトです。</li>
<li><a href="https://red.terasu.jpn.com/">新台RED</a><br>パチンコ・パチスロの導入前の新台を、みんなの期待度と稼働後の「また打ちたい」でランキングするサイトです。</li>
<li><a href="https://webkakin.terasu.jpn.com/">ウェブ課金おトク比較</a><br>スマホゲームの公式ウェブショップとアプリ内課金を、同じ値段でもらえる個数で比べるサイトです。</li>
<li><a href="https://p-next.net/">テナントの窓口 長野店</a><br>長野県の貸店舗・売店舗・テナント・事業用地を探せる、事業用不動産の専門店です。（株式会社ピーネクスト）</li>
</ul>
</section>
<p><a href="{self.url('/about/')}">このサイトについて</a>｜<a href="{self.url('/privacy/')}">プライバシーポリシー</a>｜<a href="{self.url('/sitemap/')}">サイトマップ</a></p>
<p>© {self.today.year} {esc(cfg['operator'])}</p>
</div>
</footer>
{scripts}</body>
</html>
"""
        dest = DIST / path.lstrip("/")
        if path.endswith("/"):
            dest = dest / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(out, encoding="utf-8")
        if path != "/404.html":
            self.pages.append((path, lastmod or self.cfg["facts_checked_on"], index))

    def guide_cards(self, exclude=None, category="yamanote", arts=None, limit=None):
        arts = [a for a in (arts if arts is not None else self.guides(category)) if a["slug"] != exclude][:limit]
        cards = "".join(
            f'<a class="card" href="{self.url("/" + a["slug"] + "/")}"><strong>{esc(a["nav"])}</strong>'
            f'<span>{esc(a["description"])}</span></a>'
            for a in arts)
        return f'<div class="cards">{cards}</div>'

    def cat_cards(self):
        cards = "".join(
            f'<a class="card" href="{self.url("/c/" + c["slug"] + "/")}"><strong>{esc(c["name"])}</strong>'
            f'<span>{esc(c["description"])}</span></a>'
            for c in self.cats if self.guides(c["slug"]))
        return f'<div class="cards">{cards}</div>'

    def station_picker(self):
        chips = "".join(f'<li{" class=\"wide\"" if len(self.seg(i)["a"]["name"]) > 5 else ""}><a href="{self.url(self.seg(i)["path"])}">{esc(self.seg(i)["a"]["name"])}</a></li>' for i in range(self.n))
        return ('<nav class="stpick" aria-label="駅から探す"><p class="stpick-h">駅から歩き方を探す</p>'
                f'<ul>{chips}</ul><p class="small">駅を押すと、その駅から次の駅（内回り）までの地図と歩き方を開きます。</p></nav>')

    def seg_list(self, current=None):
        lis = []
        for i in range(self.n):
            g = self.seg(i)
            cur = ' aria-current="page"' if i == current else ""
            lis.append(f'<li><a href="{self.url(g["path"])}"{cur}><span class="no">{i + 1}</span>'
                       f'{esc(g["a"]["name"])} → {esc(g["b"]["name"])}<span class="km">{g["walk"]:.1f}km・約{fmt_min(g["min4"])}</span></a></li>')
        return f'<ol class="seglist">{"".join(lis)}</ol>'

    # ---------- 各ページ ----------
    def build_home(self):
        tw = self.walk_total
        rows = []
        for i in range(self.n):
            g = self.seg(i)
            rows.append(f'<tr><td>{i + 1}</td><td><a href="{self.url(g["path"])}">{esc(g["a"]["name"])} → {esc(g["b"]["name"])}</a></td>'
                        f'<td>{g["walk"]:.1f}km</td><td>約{fmt_min(g["min4"])}</td><td>{g["cum_after"]:.1f}km</td></tr>')
        body = self.hero_banner(eager=True) + f"""
<section class="hero">
<div>
<h1>山手線一周<br>ウォーキング<br>完全ガイド</h1>
<p class="lead">山手線の30駅を、線路に沿って歩いて一周するためのガイドです。距離と時間の目安、迷いやすい所、トイレと休憩、寄り道スポットを、30の区間ごとにまとめました。</p>
<p class="cta"><a class="btn" href="{self.url('/kukan/')}">30区間ガイドを見る</a><a class="btn ghost" href="{self.url('/checker/')}">進捗チェッカーを使う</a></p>
</div>
{self.station_picker()}
</section>

<section>
<h2>山手線一周を歩くと、何キロ・何時間？</h2>
<p>山手線の線路の長さ（営業キロ）は<strong>{self.total_km}km</strong>です。歩くと信号待ちや回り道が入るため、実際に歩く距離は<strong>40〜46km</strong>ほどになります。公開されている8つの完歩記録では、動いている時間が8〜11時間半でした。食事や休憩を入れると<strong>12〜14時間</strong>が目安です。朝7時ごろに出発すると、夜7〜9時ごろに一周できる計算です。</p>
<p>完歩した8人の距離とタイム、歩数、カロリー、駅ごとの通過時刻は<a href="{self.url('/kyori-jikan/')}">山手線一周は徒歩で何時間？距離・時間・歩数のまとめ</a>でくらべています。</p>
</section>

<section>
<h2>なぜ今、山手線一周ウォーキングなのか</h2>
<p>山手線を歩いて一周するチャレンジは、10代〜20代を中心に広がっています。歩いた記録をVlogやショート動画で発信する人が多く、SHIBUYA109 lab.の「トレンド大賞2026」では体験部門の3位に選ばれました。お金をかけずに一日がかりの達成感を味わえること、駅ごとに街の表情が変わることが人気の理由です。</p>
<p class="small">出典：<a href="https://www.shibuya109.co.jp/shibuya109lab/reports/261110/" rel="noopener">SHIBUYA109 lab. トレンド大賞2026</a></p>
</section>

<section>
<h2>30区間の距離と時間</h2>
<p>東京駅から内回り（反時計回り）に回った場合の一覧です。歩く距離は営業キロの{self.factor}倍（道順を調べた区間は地図上の道のり）、時間は時速4kmで計算した目安です。区間名を押すと、その区間のルート・注意点・寄り道・休憩場所が見られます。</p>
<p>スマホの地図アプリで歩く人は、<a href="{self.url('/route/')}">山手線一周の徒歩ルートと地図（8つのGoogleマップ）</a>をどうぞ。歩いた人が迷った場所もまとめています。</p>
<div class="scroll"><table class="segtable"><thead><tr><th>#</th><th>区間</th><th>歩く距離</th><th>時間</th><th>累計</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
</section>

<section>
<h2>歩く前に読みたいガイド</h2>
{self.guide_cards()}
</section>
"""
        new = self.latest(8, exclude_category="yamanote")
        if new:
            body += f"""
<section>
<h2>新着の散歩・ウォーキングコース</h2>
{self.guide_cards(arts=new)}
<h2>テーマから探す</h2>
{self.cat_cards()}
</section>
"""
        ld = json.dumps({"@context": "https://schema.org", "@type": "WebSite", "name": self.cfg["site_name"],
                         "alternateName": ["山手線一周ウォーキング完全ガイド"], "url": self.base_url + "/", "inLanguage": "ja"},
                        ensure_ascii=False)
        body += f'<script type="application/ld+json">{ld}</script>'
        self.page("/", self.cfg["site_home_title"],
                  "山手線を歩いて一周したい人のためのガイド。歩く距離は約43km、時間は休憩込みで12〜14時間が目安です。30区間ごとのルート、迷いやすい所、トイレと休憩、寄り道スポット、持ち物、分割プランをまとめています。",
                  body, is_home=True, lastmod=self.last_update())

    def build_kukan_index(self):
        body = f"""<h1>山手線30区間の歩き方ガイド</h1>
<p class="lead">山手線の駅と駅のあいだを、1区間ずつ歩くためのガイドです。どの区間も、歩く距離と時間、ルート、注意点、寄り道スポット、休憩場所をまとめています。一周しない人の「ひと駅歩き」にも使えます。</p>
<div class="two">
<div>{self.seg_list()}</div>
<figure>{self.map_svg(links=True)}</figure>
</div>
<h2>あわせて読みたい</h2>
{self.guide_cards()}"""
        self.page("/kukan/", "山手線30区間の歩き方（駅間の距離・徒歩時間の一覧）",
                  "山手線の全30区間について、駅から次の駅まで歩いたときの距離と時間、ルート、注意点、寄り道スポット、休憩場所をまとめた一覧です。",
                  body, crumbs=[("30区間ガイド", "/kukan/")])

    def hero_banner(self, eager=False):
        load = 'fetchpriority="high"' if eager else 'loading="lazy"'
        return (f'<figure class="hero-banner"><img src="{self.url("/hero-yamanote.jpg")}" '
                f'srcset="{self.url("/hero-yamanote-960.jpg")} 960w, {self.url("/hero-yamanote.jpg")} 1600w" '
                'sizes="(max-width: 1000px) 100vw, 1000px" width="1600" height="900" '
                'alt="山手線一周ウォークの地図。約43km・30区間・休憩込み12〜14時間。池袋・新宿・渋谷・品川・東京・上野を通る一周ルートと5kmごとの目安" '
                f'{load} decoding="async"></figure>')

    def loop_map_fig(self):
        svg = walkmap.render_loop(self.st)
        if not svg:
            return ""
        (DIST / "maps").mkdir(exist_ok=True)
        (DIST / "maps" / "yamanote-loop.svg").write_text(svg, encoding="utf-8")
        m = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
        img = (f'<img class="walkmap" src="{self.url("/maps/yamanote-loop.svg")}" width="{m.group(1)}" height="{m.group(2)}" '
               'alt="山手線一周の歩くルートの地図" loading="lazy" decoding="async">')
        return (f'<figure class="walkmap-fig">{img}<figcaption>実際の歩く道のりでつないだ山手線一周のルート'
                f'（駅のあいだの道のりは各区間ページの地図と同じです）</figcaption></figure>')

    def kukan_map(self, a, b):
        fig = walkmap.figure(f"kukan-{a['slug']}-{b['slug']}",
                             [{"name": a["name"] + "駅", "lat": a["lat"], "lng": a["lng"]},
                              {"name": b["name"] + "駅", "lat": b["lat"], "lng": b["lng"]}],
                             f"{a['name']}駅から{b['name']}駅までの歩くルートの一例", label_pins=True, show_list=False)
        return f"<h2>歩くルートの地図</h2>{fig}" if fig else ""

    def article_map(self, slug):
        f = ROOT / "data" / "walks" / f"{slug}.json"
        if not f.exists():
            return ""
        w = json.loads(f.read_text(encoding="utf-8"))
        return walkmap.figure(slug, w["waypoints"], w.get("caption", "コースの地図"))

    def add_photos(self, slug, body):
        """data/photos/{slug}.json の写真を、指定の見出し（at）のすぐあとに入れる。"""
        f = ROOT / "data" / "photos" / f"{slug}.json"
        mf = ROOT / "data" / "photos" / "_meta.json"
        if not f.exists() or not mf.exists():
            return body
        meta = json.loads(mf.read_text(encoding="utf-8"))
        for ph in json.loads(f.read_text(encoding="utf-8")):
            m = meta.get(ph["file"])
            if not m or not m.get("ok") or not m.get("thumb"):
                continue
            credit = f'写真: {esc(m["artist"] or "不明")} / <a href="{esc(m["page"])}" rel="noopener">Wikimedia Commons</a>'
            credit += (f'（<a href="{esc(m["license_url"])}" rel="noopener license">{esc(m["license"])}</a>）'
                       if m.get("license_url") else f'（{esc(m["license"])}）')
            fig = (f'<figure class="photo"><img src="{esc(m["thumb"].split("?")[0])}" width="{m["w"]}" height="{m["h"]}" '
                   f'alt="{esc(ph["caption"])}" loading="lazy" decoding="async">'
                   f'<figcaption>{esc(ph["caption"])}<span class="credit">{credit}</span></figcaption></figure>')
            pat = re.compile(r"<h[23][^>]*>" + re.escape(ph["at"]) + r"</h[23]>")
            mt = pat.search(body)
            if mt:
                body = body[:mt.end()] + fig + body[mt.end():]
        return body

    def build_segments(self):
        for i in range(self.n):
            g = self.seg(i)
            a, b = g["a"], g["b"]
            prev, nxt = self.seg((i - 1) % self.n), self.seg((i + 1) % self.n)
            # 東京駅を朝7時に出て、休憩込みで時速3.5kmで進んだ場合の通過時刻
            start_clock = 7 * 60 + g["cum_before"] / 3.5 * 60
            outer_cum = self.walk_total - g["cum_after"]
            maps = ("https://www.google.com/maps/dir/?api=1&travelmode=walking"
                    f"&origin={quote(a['name'] + '駅')}&destination={quote(b['name'] + '駅')}")
            detours = "".join(f"<li>{esc(d)}</li>" for d in a["detour"])
            longest = max(range(self.n), key=lambda k: self.st[k]["km_next"])
            shortest = min(range(self.n), key=lambda k: self.st[k]["km_next"])
            rank = ""
            if i == longest:
                rank = "<p>この区間は<strong>山手線で最も長い区間</strong>です。</p>"
            elif i == shortest:
                rank = "<p>この区間は<strong>山手線で最も短い区間</strong>です。</p>"
            title = f"{a['name']}駅から{b['name']}駅まで歩くと何分？距離とルート・寄り道"
            desc = (f"山手線の{a['name']}駅から{b['name']}駅までは、歩いて約{fmt_min(g['min4'])}（約{g['walk']:.1f}km）が目安です。"
                    f"ルートの選び方、注意点、寄り道スポット、休憩できる場所をまとめています。")
            d = g["detail"]
            checked = d["checked"] if d else self.cfg["facts_checked_on"]
            if d:
                title, desc = d["title"], d["description"]
            faq = [
                (f"{a['name']}駅から{b['name']}駅まで歩くと何分かかりますか？",
                 f"約{g['walk']:.1f}kmで、普通の速さ（時速4km）なら約{fmt_min(g['min4'])}、早歩き（時速5km）なら約{fmt_min(g['min5'])}が目安です。信号待ちや寄り道をすると、もう少しかかります。"),
                (f"{b['name']}駅から{a['name']}駅へ歩く場合も同じですか？",
                 "距離と時間は同じです。坂がある区間では、向きによって上りと下りが入れ替わります。"),
            ]
            if d:  # くわしい本文にある質問は、構造化データにも入れる
                faq += [(strip_tags(q), strip_tags(ans)) for q, ans in
                        re.findall(r"<summary>(.*?)</summary>\s*(.*?)</details>", d["body"], re.S)]
            faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(ans)}</p></details>" for q, ans in faq)
            if d:
                main = self.kukan_detail(f"{a['slug']}-{b['slug']}", d)
                note = "歩く距離は、下の地図の道のりです。"
                meta = f"｜内容の確認日：{jdate(checked)}"
            else:
                main = f"""<div class="two">
<div>
<h2>ルート</h2>
<p>{esc(a['route'])}</p>
<h2>注意したいこと</h2>
<p>{esc(a['caution'])}</p>
</div>
<figure>{self.map_svg(highlight=i)}<figcaption>{esc(a['name'])}〜{esc(b['name'])}の位置</figcaption></figure>
</div>
{self.kukan_map(a, b)}
<h2>寄り道スポット</h2>
<ul>{detours}</ul>
<h2>トイレ・休憩</h2>
<p>{esc(a['rest'])}</p>
<p class="small">トイレや休憩場所は、<a href="{self.url('/toilet/')}">トイレと休憩のガイド</a>もあわせてご覧ください。</p>"""
                note = f"歩く距離は線路の距離の{self.factor}倍で見積もった目安です。"
                meta = ""
            body = f"""<article>
<h1>{esc(a['name'])}駅から{esc(b['name'])}駅まで歩く</h1>
<p class="meta">山手線 {esc(a['no'])} → {esc(b['no'])}｜内回り {i + 1}区間目{meta}</p>
<div class="answer">
<p class="big">徒歩 約{fmt_min(g['min4'])}<span>（約{g['walk']:.1f}km）</span></p>
<dl class="facts">
<div><dt>線路の距離</dt><dd>{g['km']}km</dd></div>
<div><dt>普通の速さ（時速4km）</dt><dd>約{fmt_min(g['min4'])}</dd></div>
<div><dt>早歩き（時速5km）</dt><dd>約{fmt_min(g['min5'])}</dd></div>
<div><dt>歩数</dt><dd>約{round(g['steps'], -2):,.0f}歩</dd></div>
<div><dt>消費カロリー</dt><dd>約{g['kcal']:.0f}kcal</dd></div>
</dl>
<p class="small">{note}歩数は歩幅70cm、カロリーは体重60kgで計算しています。</p>
<p><a class="btn" href="{esc(maps)}" rel="noopener">Googleマップで徒歩ルートを開く</a></p>
</div>
{rank}
{main}
<h2>山手線一周の中での位置</h2>
<p>東京駅から内回りで歩くと、この区間は{i + 1}番目で、歩き終えると累計で約{g['cum_after']:.1f}kmです。外回りで歩く場合は、{b['name']}駅から{a['name']}駅へ向かう{self.n - i}番目の区間で、累計約{outer_cum + g['walk']:.1f}km地点になります。</p>
<p>朝7時に東京駅を出て内回りで一周する場合、休憩込みで時速3.5kmほどで進むと、この区間を歩き始めるのは<strong>{fmt_clock(start_clock)}ごろ</strong>です。</p>
<h2>よくある質問</h2>
<div class="faq">{faq_html}</div>
<nav class="pager" aria-label="前後の区間">
<a href="{self.url(prev['path'])}"><span>前の区間</span>{esc(prev['a']['name'])} → {esc(prev['b']['name'])}</a>
<a href="{self.url(nxt['path'])}"><span>次の区間</span>{esc(nxt['a']['name'])} → {esc(nxt['b']['name'])}</a>
</nav>
</article>
<h2>ほかの区間</h2>
{self.seg_list(current=i)}
<h2>山手線一周の準備</h2>
{self.guide_cards()}"""
            lds = [{"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc,
                    "inLanguage": "ja", "datePublished": self.cfg["facts_checked_on"], "dateModified": checked,
                    "image": f"{self.base_url}/og.png", "mainEntityOfPage": self.base_url + g["path"],
                    "author": {"@type": "Organization", "name": self.cfg["operator"]},
                    "publisher": {"@type": "Organization", "name": self.cfg["operator"]}},
                   {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                       {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": ans}} for q, ans in faq]}]
            ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in lds)
            self.page(g["path"], title, desc, body + ld,
                      crumbs=[("30区間ガイド", "/kukan/"), (f"{a['name']}→{b['name']}", g["path"])], lastmod=checked)

    def kukan_detail(self, slug, d):
        """くわしい区間ページの本文。FAQ は共通の「よくある質問」にまとめるので、本文からは外す。"""
        body = re.sub(r"<details>.*?</details>\s*", "", d["body"], flags=re.S)
        body = self.add_photos(f"kukan-{slug}", body)
        body = re.sub(r"\{\{walk:([a-z0-9-]+)\}\}", lambda m: self.article_map(m.group(1)), body)
        lis = "".join(f'<li><a href="{esc(u)}" rel="noopener">{esc(t)}</a></li>' for t, u in d["sources_list"])
        return body + f'<h2>参考にした情報</h2><ul class="sources small">{lis}</ul>'

    def build_articles(self):
        contact = (f'<p>お問い合わせは<a href="{esc(self.cfg["contact_url"])}">こちら</a>から受け付けています。</p>'
                   if self.cfg.get("contact_url") else "")
        for a in self.articles:
            body = (a["body"].replace("{{base}}", self.base).replace("{{operator}}", esc(self.cfg["operator"]))
                    .replace("{{contact}}", contact).replace("{{total_km}}", str(self.total_km))
                    .replace("{{seglist}}", self.seg_list()).replace("{{map}}", self.map_svg(links=True))
                    .replace("{{stations}}", self.station_picker()))
            if "{{herobanner}}" in body:
                body = body.replace("{{herobanner}}", self.hero_banner())
            if "{{loopmap}}" in body:
                body = body.replace("{{loopmap}}", self.loop_map_fig())
            body = self.add_photos(a["slug"], body)
            amap = self.article_map(a["slug"])
            if amap:
                # 冒頭の要約（lead）のすぐあとに地図を入れる
                m = re.search(r"</p>", body)
                body = body[:m.end()] + amap + body[m.end():] if m else amap + body
            if "{{legs}}" in body:
                body = body.replace("{{legs}}", self.legs_html())
            if "{{gmaps}}" in body:
                body = body.replace("{{gmaps}}", self.gmaps_html())
            if "{{plans}}" in body:
                body = body.replace("{{plans}}", self.plans_html())
            is_guide = a["order"] < 50
            cat = self.cat[a["category"]]
            meta = f'<p class="meta">内容の確認日：{jdate(a["checked"])}</p>' if is_guide else ""
            extra = ""
            if a["sources_list"]:
                lis = "".join(f'<li><a href="{esc(u)}" rel="noopener">{esc(t)}</a></li>' for t, u in a["sources_list"])
                extra += f'<h2>参考にした情報</h2><ul class="sources small">{lis}</ul><p class="small">いずれも{jdate(a["checked"])}に確認した内容です。</p>'
            if is_guide:
                extra += (f'<h2>あわせて読みたい</h2>{self.guide_cards(exclude=a["slug"], category=a["category"], limit=8)}'
                          f'<p><a href="{self.url("/c/" + cat["slug"] + "/")}">{esc(cat["name"])}の記事をすべて見る</a></p>')
            lds = []
            if is_guide:
                lds.append({"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "description": a["description"],
                            "inLanguage": "ja", "datePublished": a["published"], "dateModified": a["checked"],
                            "image": f"{self.base_url}/og.png", "mainEntityOfPage": f'{self.base_url}/{a["slug"]}/',
                            "author": {"@type": "Organization", "name": self.cfg["operator"]},
                            "publisher": {"@type": "Organization", "name": self.cfg["operator"]}})
            if a.get("faq") == "yes":
                qa = re.findall(r"<summary>(.*?)</summary>\s*(.*?)</details>", body, re.S)
                lds.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                    {"@type": "Question", "name": strip_tags(q), "acceptedAnswer": {"@type": "Answer", "text": strip_tags(ans)}}
                    for q, ans in qa]})
            ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in lds)
            self.page(f'/{a["slug"]}/', a["title"], a["description"],
                      f'<article><h1>{esc(a.get("h1", a["title"]))}</h1>{meta}{body}{extra}</article>{ld}',
                      crumbs=([(cat["name"], f'/c/{cat["slug"]}/')] if is_guide and cat["slug"] != "yamanote" else [])
                      + [(a["nav"], f'/{a["slug"]}/')], lastmod=a["checked"] if is_guide else None)

    def build_categories(self):
        for c in self.cats:
            arts = sorted(self.guides(c["slug"]), key=lambda a: (a["order"], a["published"]))
            if not arts:
                continue
            body = (f'<h1>{esc(c["name"])}</h1><p class="lead">{esc(c["intro"])}</p>'
                    f'{self.guide_cards(arts=arts)}<h2>ほかのテーマ</h2>{self.cat_cards()}')
            self.page(f'/c/{c["slug"]}/', c["title"], c["description"], body,
                      crumbs=[(c["name"], f'/c/{c["slug"]}/')], lastmod=max(a["checked"] for a in arts))

    def legs_html(self):
        """東京駅から内回りで歩いたときの、主な駅までの距離・時間・通過時刻の表。"""
        stops = ["ueno", "nippori", "ikebukuro", "shinjuku", "shibuya", "shinagawa", "tokyo"]
        idx = {s["slug"]: i for i, s in enumerate(self.st)}
        rows, prev = [], 0
        for slug in stops:
            k = idx[slug] or self.n
            leg, cum = sum(self.walks_km[prev:k]), sum(self.walks_km[:k])
            rows.append(f'<tr><td>{esc(self.st[prev]["name"])} → {esc(self.st[k % self.n]["name"])}</td><td>約{leg:.1f}km</td>'
                        f'<td>約{fmt_min(leg / 4 * 60)}</td><td>約{cum:.1f}km・{fmt_clock(7 * 60 + cum / 3.5 * 60)}ごろ</td></tr>')
            prev = k
        return ('<table><thead><tr><th>区間</th><th>距離</th><th>歩く時間</th><th>累計・着く時刻</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>')

    def gmaps_html(self):
        """一周を8つに分けて、Googleマップの徒歩ルートで開くリンクの表。

        スマホのブラウザでは経由地が3つまでなので、4区間ずつに分ける。
        """
        cuts = [0, 4, 8, 12, 16, 20, 24, 28, 30]
        rows = []
        for n, (i, j) in enumerate(zip(cuts, cuts[1:]), 1):
            names = [self.st[k % self.n]["name"] for k in range(i, j + 1)]
            km = sum(self.walks_km[i:j])
            url = ("https://www.google.com/maps/dir/?api=1&travelmode=walking"
                   f"&origin={quote(names[0] + '駅')}&destination={quote(names[-1] + '駅')}"
                   f"&waypoints={quote('|'.join(x + '駅' for x in names[1:-1]))}")
            rows.append(f'<tr><td><a href="{esc(url)}" rel="noopener">{n}. {esc(names[0])} → {esc(names[-1])}</a></td>'
                        f'<td>{esc("、".join(names[1:-1]))}</td><td>約{km:.1f}km</td><td>約{fmt_min(km / 4 * 60)}</td></tr>')
        return ('<table><thead><tr><th>地図を開く</th><th>通る駅</th><th>距離</th><th>歩く時間</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table>')

    def plans_html(self):
        out = []
        for days, label in [(2, "2日に分ける"), (3, "3日に分ける"), (4, "4回に分ける")]:
            tgt = self.total_km / days
            cuts, c = [0], 0.0
            for i, s in enumerate(self.st):
                prev = c
                c += s["km_next"]
                k = len(cuts)
                if k < days and c >= tgt * k:
                    cuts.append(i + 1 if abs(c - tgt * k) <= abs(prev - tgt * k) else i)
            cuts.append(self.n)
            rows = []
            for d in range(days):
                a, b = cuts[d], cuts[d + 1]
                km = sum(s["km_next"] for s in self.st[a:b]) * self.factor
                rows.append(f'<tr><td>{d + 1}日目</td><td>{esc(self.st[a]["name"])} → {esc(self.st[b % self.n]["name"])}</td>'
                            f'<td>{b - a}区間</td><td>約{km:.1f}km</td><td>約{fmt_min(km / 4 * 60)}</td></tr>')
            out.append(f'<h3>{label}</h3><div class="scroll"><table><thead><tr><th>日</th><th>区間</th><th>区間数</th><th>歩く距離</th><th>歩く時間</th></tr></thead>'
                       f'<tbody>{"".join(rows)}</tbody></table></div>')
        return "".join(out)

    def build_checker(self):
        data = [{"name": s["name"], "km": s["km_next"], "path": self.url(self.seg(i)["path"])} for i, s in enumerate(self.st)]
        body = f"""<h1>山手線一周 進捗チェッカー</h1>
<p class="lead">歩き終えた区間にチェックを入れると、残りの距離と時間が分かります。スタート駅、回る向き、ペースを変えると、区間の順番と時間を計算し直します。記録はお使いの端末のブラウザにだけ保存されます。</p>
<div class="tool">
<div class="ctl">
<label>スタート駅<select id="start"></select></label>
<label>回る向き<select id="dir"><option value="1">内回り（反時計回り）</option><option value="-1">外回り（時計回り）</option></select></label>
<label>ペース（分/km）<input id="pace" type="number" min="8" max="25" step="0.5" value="15" inputmode="decimal"></label>
</div>
<div class="prog" aria-live="polite"><strong id="pTxt"></strong><div class="bar"><i id="pBar"></i></div><span id="pRest"></span></div>
<ol id="clist" class="clist"></ol>
<p><button id="reset" type="button" class="ghost">記録を消す</button></p>
</div>
<p class="small">ペースの目安：信号待ちを含めて普通に歩くと1kmあたり13〜15分、早歩きで11〜12分です。</p>
<h2>あわせて読みたい</h2>
{self.guide_cards()}
<script id="seg-data" type="application/json">{json.dumps(data, ensure_ascii=False)}</script>"""
        self.page("/checker/", "山手線一周 進捗チェッカー（残り距離と時間の計算）",
                  "山手線一周ウォーキングの進捗をチェックできる無料ツール。歩いた区間に印をつけると、残りの距離と時間を計算します。スタート駅、内回りと外回り、ペースを選べます。",
                  body, crumbs=[("進捗チェッカー", "/checker/")],
                  scripts=f'<script src="{self.url("/checker.js")}" defer></script>\n')

    def build_sitemaps(self):
        lis = "".join(f'<li><a href="{self.url(p)}">{esc(p)}</a></li>' for p, _, idx in self.pages if idx)
        self.page("/sitemap/", "サイトマップ", "山手線一周ウォークの全ページの一覧です。",
                  f"<h1>サイトマップ</h1><h2>30区間ガイド</h2>{self.seg_list()}"
                  + "".join(f'<h2>{esc(c["name"])}</h2>{self.guide_cards(category=c["slug"])}' for c in self.cats if self.guides(c["slug"])),
                  crumbs=[("サイトマップ", "/sitemap/")], lastmod=self.last_update())
        urls = "".join(f"<url><loc>{esc(self.base_url + p)}</loc><lastmod>{lm}</lastmod></url>"
                       for p, lm, idx in self.pages if idx)
        (DIST / "sitemap.xml").write_text(
            f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
            encoding="utf-8")
        (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {self.base_url}/sitemap.xml\n", encoding="utf-8")
        ad = self.cfg.get("adsense_client", "")
        if re.fullmatch(r"ca-pub-\d{10,20}", ad or ""):
            (DIST / "ads.txt").write_text(f"google.com, {ad.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")

    def build_404(self):
        self.page("/404.html", "ページが見つかりません", "お探しのページは見つかりませんでした。",
                  f'<h1>ページが見つかりません</h1><p>お探しのページは移動したか、なくなった可能性があります。</p>'
                  f'<p><a href="{self.url("/")}">トップページへ</a>｜<a href="{self.url("/kukan/")}">30区間ガイドへ</a></p>',
                  index=False)

    def build(self):
        if DIST.exists():
            shutil.rmtree(DIST)
        DIST.mkdir()
        for f in (ROOT / "static").iterdir():
            shutil.copy(f, DIST / f.name)
        host = urlparse(self.base_url).hostname or ""
        if host and not host.endswith("github.io") and host != "localhost" and not self.base:
            (DIST / "CNAME").write_text(host + "\n", encoding="utf-8")
        self.build_home()
        self.build_kukan_index()
        self.build_segments()
        self.build_articles()
        self.build_categories()
        self.build_checker()
        self.build_404()
        self.build_sitemaps()
        print(f"built {len(self.pages)} pages -> {DIST}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url")
    Site(ap.parse_args().base_url).build()
