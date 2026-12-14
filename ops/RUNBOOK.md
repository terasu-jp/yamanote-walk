# 日次運用の手順（Claude が毎朝6時台に実行する）

村山さん（株式会社TERASU）の決定（2026-12-14）: 毎朝6時台に自動で分析・生成し、品質チェックに通った分は人のレビューなしで自動公開する。
仕組み: Claude は `daily/YYYY-MM-DD` ブランチに push して main 向けの PR を作るだけ。GitHub Actions（`automerge.yml`）がテストを走らせ、通れば自動でマージして公開する。Claude が main に直接 push したりマージしたりはしない。

## 守ること
- `static/googlee14cb1203db343fc.html`（Search Console の所有権確認）は絶対に消さない・変えない。
- `site.config.json` の `adsense_client` / `ga4_measurement_id` / 検証コードは、村山さんの指示なしに変えない。
- 既存の URL（`/kukan/...`、`/{slug}/`）は変えない。消さない。統合するときは本文を残し、リダイレクトの仕組みがないことに注意して村山さんに相談する。
- 品質チェック（`python -m unittest discover -s tests`）に落ちた記事は公開しない。基準をゆるめない。テストを消さない・スキップしない。
- 確認できない事実は書かない。ネットの情報は一次情報（自治体・施設・鉄道会社の公式サイト）を優先する。
- 1日に新規・加筆あわせて **最大3本**。AdSense 審査中（`site.config.json` の `adsense_client` が空、または ops/strategy.md に審査中とある間）は **最大2本**。
- 他社サイトの文章を写さない。地図画像・写真を無断で載せない。

## 毎日の手順
1. **状況を読む**
   - `ops/strategy.md`（方針）、`ops/backlog.json`（候補）、`ops/reports/` の直近7日分。
   - `ops/data/history.csv`、`gsc-28d.json`、`gsc-pages.json`、`ga4-28d.json`（あれば）。数字がまだ無い・古い場合はその旨を日報に書き、backlog の優先度だけで決める。
2. **月曜日だけ: マクロ分析**（下の「週次の手順」）。
3. **今日作るものを決める（ミクロ）**。次の順で 2〜3 本選ぶ。
   1. deadline が近い季節記事（締切の 14 日以内）
   2. Search Console で表示回数が多いのに順位 8〜30 位のページ → そのページの加筆（type: update）
   3. 表示されているがサイトに専用ページがない検索語 → 新規（backlog に追加してから作る）
   4. backlog の priority 順
   選んだ理由を日報に書く。
4. **調べる**: 1本ごとに Web 検索で一次情報を確認する（コースの順路、駅からの距離、所要時間、施設名、開門・開館時間、季節の見ごろ時期）。距離はおおよその徒歩距離を地図上の道のりから見積もり、「約」をつける。
5. **書く**（下の「記事の形式」）。
6. **確認する**: `python build.py --base-url https://walk.terasu.jpn.com` と `python -m unittest discover -s tests -v`。落ちたら直す。直せない記事は `content/` から外し、backlog の status を `blocked` にして理由を note に書く。
7. **backlog を更新**: 作った item の status を `done`、`url` に公開 URL、`date` に日付。
8. **日報**: `ops/reports/YYYY-MM-DD.md` に、作った/直したページ（URL）、選んだ理由、確認した出典、数字の前日・前週比、明日以降に回したもの、困っていることを書く。
9. **公開**: `git checkout -b daily/YYYY-MM-DD`（同じ日の2回目は `daily/YYYY-MM-DD-2`）で commit し、`git push -u origin <ブランチ>`（ネットワークエラーは最大4回やり直す）。`gh api repos/terasu-jp/yamanote-walk/pulls -f title=... -f head=<ブランチ> -f base=main -f body=...` で PR を作る（本文に日報の要点）。コミットメッセージは日本語で「日次更新 YYYY-MM-DD: 記事名…」。
10. **公開の確認**: 数分後に `gh api repos/terasu-jp/yamanote-walk/pulls/<番号> --jq .merged` が true になり、「公開」ワークフローが成功し、新しい URL が 200 を返すこと（`curl -sI`）を確かめる。マージされない場合は Actions のログを見て原因を直し、同じブランチに push し直す。直せない場合は日報に書いて PR を残し、村山さんへの要対応事項として返す。
11. 最後に、日報の要点（作ったページ、数字、要対応事項）を3〜5行で返して終わる。

## 週次の手順（月曜）
- 直近28日と前の28日を比べ、カテゴリ別・ページ別の伸びを見る。
- `ops/strategy.md` を更新: 優先カテゴリ、次に広げるエリア・路線、季節カレンダー、品質の課題。日付を更新。
- `ops/backlog.json` に新しい候補を 10〜20 件足し、優先度を付け直す。古い記事（checked が90日以上前）の再確認を update として入れる。
- 新しいカテゴリが必要なら `data/categories.json` に追加する（記事が3本以上たまる見込みがあるときだけ）。
- 週次の結論を日報の冒頭に書く。

## 記事の形式
`content/a-YYYY-MM-DD-{slug}.html` に保存する。先頭はメタ情報、`---` の行のあとが本文の HTML。

```
slug: yanesen-sanpo
nav: 谷根千の散歩コース
title: 谷根千散歩コース｜日暮里から根津まで約4km・2時間の歩き方
h1: 谷根千（谷中・根津・千駄木）の散歩コース：日暮里駅から根津駅まで
description: 谷根千を歩いて回る散歩コースです。日暮里駅から谷中銀座、千駄木、根津神社を通って根津駅まで約4km、2時間ほど。順路、見どころ、休憩やトイレの場所をまとめました。
category: tokyo-sanpo
published: 2026-12-15
checked: 2026-12-15
auto: yes
sources: 台東区 谷中地区の案内|https://...;;文京区 根津神社|https://...
---
<p class="lead">（このコースがどんな人に向くか、距離と時間の要点を2〜3文で）</p>
<h2>コースの概要</h2> 距離・時間・歩数・スタートとゴールの駅・向いている季節や時間帯
<h2>順路</h2> <ol> で、曲がる場所や目印つきの手順
<h2>見どころ</h2> 立ち寄る場所ごとに短い説明
<h2>休憩・トイレ・食事</h2>
<h2>歩くときの注意</h2> 坂・階段・混雑・開門時間など
<h2>よくある質問</h2> （任意）
```
- 1行のメタ情報は `key: value`（コロンのあとに半角スペース）。値に改行を入れない。
- `sources` は `名前|URL` を `;;` でつなぐ。2件以上。https のみ。
- title は 20〜60 文字、description は 60〜160 文字。本文はタグを除いて 2500 文字以上、`<h2>` 3つ以上。
- 季節記事は年を明記し（例: 2027年の見ごろ予想）、見ごろ・開催期間は公式発表を出典にする。
- サイト内の関連ページ（区間ページ `/kukan/{a}-{b}/` や他の記事）へのリンクを本文に入れる。リンクは `{{base}}/slug/` の形で書く。
- 加筆（type: update）は既存ファイルを直し、`checked` を今日に、必要なら `sources` を足す。`published` は変えない。
