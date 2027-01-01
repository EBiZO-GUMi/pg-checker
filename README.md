# ポルノグラフィティ ライブ聴いたチェッカー

ライブで聴いたことある曲をチェックする非公式ファンサイト。
https://ebizo-gumi.github.io/pg-checker/porno_live_checker_full.html

## 仕組み

- 本体は `porno_live_checker_full.html` 1枚。楽曲リスト（`sections`）と
  ライブセトリ（`livesData`）はHTML内に埋め込まれている。
- チェック状態は localStorage（キー `pg_live_v4`）に保存される。
  Firebase を設定すると X（Twitter）ログインでクラウド保存もできる（後述）。

## データ自動更新

GitHub Actions（`.github/workflows/update.yml`）が毎週月曜9時（JST）に
`scripts/update_data.py` を実行し、差分があれば自動コミットする。
手動実行は Actions タブの「データ自動更新」→ Run workflow。

- **ライブセトリ**: LiveFans の過去公演一覧から未登録公演を探し、
  各公演ページのセットリストを取り込む。セトリ未投稿の公演は見送って
  次回以降に再取得する（直近1年分まで遡って探す）。
- **楽曲**: iTunes Search API（JP）で 2025-11-20 以降のリリースを走査し、
  未登録曲を「新着（自動追加）」セクションへ追加する。
  インスト／カラオケ／TV size 等の派生版は除外し、表記ゆれ
  （全角半角・括弧書きのバージョン表記など）は照合時に吸収する。

### 限界・注意

- LiveFans / iTunes の掲載内容に依存する。セトリの誤り・未投稿、
  未発売曲（ライブ先行披露など）は取り込めない。
- 自動追加された曲のセクション振り分け（アルバム／シングル等）や
  同名曲のグループ連動（`group`）は自動では付かない。
  気になったら HTML 内の `sections` を手で直す（曲IDは変えないこと。
  変えると保存済みチェックが外れる）。
- 取得に失敗した週は何も書き換えずにエラー終了する（Actions が赤くなる）。

ローカルで試す場合:

```bash
python3 scripts/update_data.py --dry-run   # 差分表示のみ
python3 scripts/update_data.py             # 実際にHTMLを更新
```

## Xログイン保存（Firebase）

未設定でも localStorage のみで完全動作する。設定するとヘッダーに
「Xでログインして保存」ボタンが出て、チェック状態が
Firestore の `users/{uid}` に保存され、端末間で同期される。
ログイン時はクラウドとローカルのチェックを和集合でマージする
（そのため、片方の端末でリセットしても、もう片方に残っていると復活する）。

### セットアップ手順（1回だけ）

1. https://console.firebase.google.com/ でプロジェクトを作成（無料の Spark プランで十分）。
2. X Developer Portal（https://developer.x.com/）でアプリを作成し、
   API Key と API Key Secret を取得する。アプリの User authentication settings で
   OAuth 1.0a を有効化し、Callback URI に
   `https://<FirebaseプロジェクトID>.firebaseapp.com/__/auth/handler` を登録する
   （プロジェクトIDは手順1で作成したもの）。
3. Firebase の「Authentication」→「始める」→ ログイン方法で **Twitter** を有効化し、
   手順2の API Key / API Key Secret を登録する。
4. 「Firestore Database」→「データベースの作成」（本番モード、ロケーションは asia-northeast1 推奨）。
5. Firestore の「ルール」タブに以下を貼って公開する（本人のみ読み書き可）:

   ```
   rules_version = '2';
   service cloud.firestore {
     match /databases/{database}/documents {
       match /users/{uid} {
         allow read, write: if request.auth != null && request.auth.uid == uid;
       }
     }
   }
   ```

6. 「プロジェクトの設定」→「マイアプリ」→ ウェブアプリ（`</>`）を追加し、
   表示される `firebaseConfig` を `firebase-config.js` に貼る。
7. Authentication の「設定」→「承認済みドメイン」に
   `ebizo-gumi.github.io` を追加する。

`firebase-config.js` の apiKey は公開されても問題ない識別子で、
アクセス制御は上記ルールと承認済みドメインで行う。

## 参戦マップ

ライブセトリタブの各公演に「参戦した」トグルがあり、付けた公演の
都道府県が「参戦マップ」タブの日本地図に色塗りされる
（濃さは参戦公演数。都道府県タップで参戦公演一覧）。
参戦記録は localStorage（キー `pg_attended_v1`）に保存され、
Firebase ログイン時は曲チェックと一緒に Firestore へ同期される。
参戦トグルと曲チェックは独立していて、参戦ONでセトリが
自動チェックされることはない（全チェックは公演パネル内のボタンから）。

都道府県は会場名末尾の括弧書きから判定する（全895公演中885公演、
98.9%で判定可。会場名が空の10公演は地図に反映されない）。
地図の都道府県パスは、地球地図日本（国土地理院）のデータを
https://github.com/dataofjapan/land 経由で入手し簡略化したもの
（非営利利用・出典明記。沖縄は左上にインセット表示し、
小笠原・奄美などの遠方離島は省略）。
