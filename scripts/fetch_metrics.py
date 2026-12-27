#!/usr/bin/env python3
"""Search Console と GA4 の数字を取ってきて ops/data/ に保存する（GitHub Actions から毎日実行）。

環境変数（認証はどちらか一方）:
  GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET / GOOGLE_OAUTH_REFRESH_TOKEN
                  村山さんの Google アカウントで一度だけ許可して得た読み取り専用の更新トークン（優先）
  GOOGLE_SA_KEY   サービスアカウントの JSON 鍵（中身そのもの）
  GSC_SITE_URL    例 https://walk.terasu.jpn.com/
  GA4_PROPERTY_ID 例 123456789（未設定なら GA4 は取らない）

出力:
  ops/data/gsc-28d.json   直近28日の 検索語×ページ（表示回数・クリック・順位）
  ops/data/gsc-pages.json 直近28日のページ別合計
  ops/data/ga4-28d.json   直近28日のページ別PV
  ops/data/history.csv    日別の合計（1日1行、追記）
  ops/data/index.json     サイトマップの各ページが Google に登録されているか（URL 検査 API、読み取りのみ）
"""
import csv
import datetime as dt
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import requests
from google.oauth2 import credentials as user_credentials
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

OUT = Path(__file__).resolve().parent.parent / "ops" / "data"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly",
          "https://www.googleapis.com/auth/analytics.readonly"]


def session():
    cid = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
    refresh = os.environ.get("GOOGLE_OAUTH_REFRESH_TOKEN", "").strip()
    if cid and secret and refresh:
        cred = user_credentials.Credentials(None, refresh_token=refresh, client_id=cid, client_secret=secret,
                                            token_uri="https://oauth2.googleapis.com/token", scopes=SCOPES)
        return AuthorizedSession(cred)
    key = os.environ.get("GOOGLE_SA_KEY", "").strip()
    if not key:
        sys.exit("認証情報が未設定なので取得をとばします")
    cred = service_account.Credentials.from_service_account_info(json.loads(key), scopes=SCOPES)
    return AuthorizedSession(cred)


def gsc(s, site, start, end, dims, limit=25000):
    url = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query"
    r = s.post(url, json={"startDate": str(start), "endDate": str(end), "dimensions": dims, "rowLimit": limit})
    r.raise_for_status()
    return [dict(zip(dims, row["keys"]), clicks=row["clicks"], impressions=row["impressions"],
                 ctr=round(row["ctr"], 4), position=round(row["position"], 1)) for row in r.json().get("rows", [])]


def ga4(s, prop, start, end, dims, metrics):
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport"
    r = s.post(url, json={"dateRanges": [{"startDate": str(start), "endDate": str(end)}],
                          "dimensions": [{"name": d} for d in dims], "metrics": [{"name": m} for m in metrics],
                          "limit": 10000})
    r.raise_for_status()
    rows = []
    for row in r.json().get("rows", []):
        d = {k: v["value"] for k, v in zip(dims, row["dimensionValues"])}
        d.update({k: int(float(v["value"])) for k, v in zip(metrics, row["metricValues"])})
        rows.append(d)
    return rows


def inspect(s, site):
    """公開中のサイトマップの全 URL について、Google への登録状況を調べる。"""
    xml = requests.get(site.rstrip("/") + "/sitemap.xml", timeout=30)  # 自分のサイトには認証トークンを送らない
    xml.raise_for_status()

    def one(url):
        r = s.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
                   json={"inspectionUrl": url, "siteUrl": site, "languageCode": "ja"})
        r.raise_for_status()
        st = r.json().get("inspectionResult", {}).get("indexStatusResult", {})
        return {"page": url, "verdict": st.get("verdict", ""), "state": st.get("coverageState", ""),
                "last_crawl": st.get("lastCrawlTime", ""), "google_canonical": st.get("googleCanonical", "")}

    with ThreadPoolExecutor(6) as ex:  # 1ページに数秒かかるので、並べて調べる（上限は1日2000件・1分600件）
        rows = list(ex.map(one, re.findall(r"<loc>(.*?)</loc>", xml.text)))
    return rows


def main():
    s = session()
    OUT.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    end = today - dt.timedelta(days=2)          # Search Console は2〜3日遅れ
    start = end - dt.timedelta(days=27)
    site = os.environ.get("GSC_SITE_URL", "https://walk.terasu.jpn.com/")
    summary = {"fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "gsc_range": [str(start), str(end)]}

    rows = gsc(s, site, start, end, ["query", "page"])
    (OUT / "gsc-28d.json").write_text(json.dumps({**summary, "rows": rows}, ensure_ascii=False, indent=0), encoding="utf-8")
    pages = gsc(s, site, start, end, ["page"])
    (OUT / "gsc-pages.json").write_text(json.dumps({**summary, "rows": pages}, ensure_ascii=False, indent=0), encoding="utf-8")
    by_day = gsc(s, site, start, end, ["date"])

    prop = os.environ.get("GA4_PROPERTY_ID", "").strip()
    ga_day = {}
    if prop:
        y = today - dt.timedelta(days=1)
        g = ga4(s, prop, y - dt.timedelta(days=27), y, ["pagePath"], ["screenPageViews", "activeUsers"])
        (OUT / "ga4-28d.json").write_text(json.dumps({**summary, "ga4_range": [str(y - dt.timedelta(days=27)), str(y)], "rows": g},
                                                     ensure_ascii=False, indent=0), encoding="utf-8")
        for r in ga4(s, prop, y - dt.timedelta(days=27), y, ["date"], ["screenPageViews", "activeUsers"]):
            ga_day[f'{r["date"][:4]}-{r["date"][4:6]}-{r["date"][6:]}'] = r

    hist = OUT / "history.csv"
    old = {}
    if hist.exists():
        with hist.open(encoding="utf-8") as f:
            old = {r["date"]: r for r in csv.DictReader(f)}
    for r in by_day:
        old.setdefault(r["date"], {"date": r["date"]}).update(gsc_clicks=r["clicks"], gsc_impressions=r["impressions"],
                                                              gsc_position=r["position"])
    for d, r in ga_day.items():
        old.setdefault(d, {"date": d}).update(pv=r["screenPageViews"], users=r["activeUsers"])
    cols = ["date", "pv", "users", "gsc_clicks", "gsc_impressions", "gsc_position"]
    with hist.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for d in sorted(old):
            w.writerow({c: old[d].get(c, "") for c in cols})
    try:  # 登録状況が取れなくても、ほかの数字は保存する
        idx = inspect(s, site)
        (OUT / "index.json").write_text(json.dumps({"fetched_at": summary["fetched_at"], "rows": idx}, ensure_ascii=False, indent=0),
                                        encoding="utf-8")
        print(f"登録済み {sum(r['verdict'] == 'PASS' for r in idx)} / {len(idx)} ページ")
    except Exception as e:  # noqa: BLE001
        print(f"登録状況は取得できませんでした: {type(e).__name__}")
    print(f"GSC {len(rows)} 行, ページ {len(pages)}, GA4 {'あり' if prop else 'なし'}")


if __name__ == "__main__":
    main()
