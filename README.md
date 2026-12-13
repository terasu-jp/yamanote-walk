# 山手線一周ウォーク（山手線一周ウォーキング完全ガイド）

山手線を歩いて一周したい人のための、30区間の歩き方ガイド。静的サイトで、`main` に push すると GitHub Actions が GitHub Pages に公開します。収益は Google AdSense を想定しています。

## 手元で動かす

```
python build.py --base-url http://localhost:8000 && python -m http.server -d dist
python -m unittest discover -s tests
```

## ファイル

- `site.config.json` サイト名、公開URL、Search Console の確認コード、GA の測定ID（`ga4_measurement_id`）、AdSense のサイト運営者ID（`adsense_client`、`ca-pub-…`）
- `data/stations.json` 30駅の位置、次の駅までの営業キロ、区間ごとのルート・注意点・寄り道・休憩
- `content/*.html` 記事（先頭の `key: value` がタイトルなど。`order` が 50 未満はガイド記事としてカードに並ぶ）
- `static/` CSS、進捗チェッカーの JS、アイコン、共有用画像（`scripts/make_og.py` で作り直せる）

## ページ

| URL | 中身 | 狙う検索 |
|---|---|---|
| `/` | 総合ガイド、路線図、30区間の一覧 | 山手線一周 歩く / 徒歩 / ウォーキング |
| `/kukan/{駅}-{次の駅}/` ×30 | 駅間の徒歩時間、ルート、寄り道、休憩 | 大崎 品川 歩く / 日暮里から西日暮里 徒歩 |
| `/kyori-jikan/` | 距離・時間・歩数・カロリー | 山手線一周 何時間 / 何キロ / 何歩 |
| `/route/` `/mochimono/` `/toilet/` `/bunkatsu/` `/kisetsu/` `/kotsu/` `/faq/` | テーマ記事 | ルート / 持ち物 / トイレ / 2日 / 夏・冬・夜 / コツ |
| `/checker/` | 進捗チェッカー（端末に保存） | 回遊とブックマーク用 |

## 数字の決まり

- 歩く距離 = 営業キロ × 1.25（`walk_factor`）。完歩記録の 43〜46km に合わせた目安。
- 時間は時速4km（早歩き5km）、歩数は歩幅70cm、カロリーはメッツ3.0・体重60kg。

## AdSense を入れるとき

1. `site.config.json` の `adsense_client` に `ca-pub-…` を入れて push すると、全ページに自動広告のタグが入り、`ads.txt` も出力されます。
2. `ads.txt` はルートドメイン（terasu.jpn.com）にも置く必要があります。
3. プライバシーポリシー（`/privacy/`）には、広告と Cookie の説明を最初から載せています。
