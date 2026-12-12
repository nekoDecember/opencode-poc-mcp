# MCPの設定と使い方

[導入と管理画面の説明に戻る](../README.md)

## Gitと外部検索を追加する

GiteaのリポジトリをREADMEなどで初期化してから、使う機能の設定を `.env` に記入します。

- 資料を保存する場合は `KNOWLEDGE_REPO_URL`、日報を読む場合は `DAILY_REPO_URL` にHTTPSのURLを指定します。URLに認証情報を含めないでください。
- ブランチはどちらも初期値が `main` です。`KNOWLEDGE_REPO_BRANCH` と `DAILY_REPO_BRANCH` で変更できます。日報は `DAILY_FILE` にリポジトリ内の相対パスを指定します。初期値は `daily.md` です。
- 認証が必要な場合は `GITEA_USERNAME` と `GITEA_PASSWORD` を設定します。HTTPS Basic認証に対応したアクセストークンもパスワード欄に指定できます。コミットの作成者は `MCP_GIT_AUTHOR_NAME` と `MCP_GIT_AUTHOR_EMAIL` で指定できます。
- Tavilyを使うときだけ `TAVILY_API_KEY` を設定します。キーがなくても手元の資料を検索できます。

設定後は `docker compose up -d --wait` を実行してください。管理画面の「接続設定」で設定状況を確認できます。実際にGitへ接続するのは `repo_sync` を呼び出したときです。

## 手元の資料を検索する

対象はUTF-8の `.md`、`.mdx`、`.txt`、`.rst` です。文字列を含む節を検索します。PDFや画像のOCRには対応していません。

- **フォルダから読む場合**は、検索を許可する資料だけを置いたディレクトリを `.env` の `DOCS_HOST_DIR` に指定します。既定では同梱の `docs` を読み取り専用で使います。
- **Gitから読む場合**は、`.env` の `KNOWLEDGE_DOCS_DIR` に `docs` などの相対パスを指定します。ルート全体なら `.` を指定します。先に `repo_sync` を実行し、次に `docs_index` に `{"source":"git:knowledge"}` を渡します。未コミットの本文も対象です。結果の `revision` は索引作成時のHEADです。
- 版を区別したい場合は `config/config.toml` の `[documents]` または対象のリポジトリ設定に `version = "1.0"` のように記入します。複数の版を扱う場合は別のリポジトリIDを使い、検索対象を選びます。

| ツール | 呼び出し例 |
| --- | --- |
| `docs_index` | `{"source":"local"}` で資料の索引を作成・更新 |
| `docs_search` | `{"terms":["設定","locator.click"],"sources":["local","git:knowledge"],"limit":5}` |
| `docs_read` | `{"result_id":"検索結果のid"}` で該当する節を読む |

検索語は1〜6個で、すべてを含む節を返します。3文字以上はSQLite FTS5のtrigramとBM25を使い、見出しとファイル名を重く評価します。1〜2文字は部分一致で探します。検索結果にはフォルダ内の相対パス、節の先頭行、見出し、抜粋、索引作成日時が含まれます。

資料を変更したら `docs_index` を再実行してください。自動更新はしません。索引の更新後は以前の結果IDを使えません。未索引の登録先は `not_indexed` で確認できます。索引には本文のコピーが残ります。資料を削除した場合も再索引が必要です。保存先は `/data/documents.sqlite3` です。

1ファイル2MB、登録先ごとに合計100MB、1万ファイルまでです。隠しファイルと隠しフォルダ、シンボリックリンク、`node_modules`、`__pycache__` は除きます。対象拡張子のうち、2MBを超えるファイル、UTF-8で読めないファイルなどは `skipped` に数えます。

## プロキシ

`.env`または起動シェルで`http_proxy`・`https_proxy`・`no_proxy`と大文字版を設定できる。空でなければ小文字を優先し、両方を同じ値にそろえる。HTTPとHTTPSには、同じ通常のHTTPプロキシURLを設定する。

```dotenv
http_proxy=http://proxy.example.internal:8080
https_proxy=http://proxy.example.internal:8080
no_proxy=localhost,127.0.0.1,mcp,gitea.example.internal,.example.internal
```

| 通信 | 反映方法 |
| --- | --- |
| Python検索通信 | HTTPXの`trust_env=True`で環境変数を読む |
| GitのHTTPS通信 | Git/libcurlへ同じ環境変数を渡す。`GIT_ASKPASS`でBasic認証を渡す |
| 実行時Chromium | Playwrightの`launch(proxy=...)`へ明示的に変換する |
| apt・pip・Chromiumのビルド時取得 | Composeの標準proxy build argsで両表記を渡す |

Playwright用の`no_proxy`はカンマ区切りに変換し、`.example.internal`は`*.example.internal`にする。単純なホスト名・ドメイン・IPを使い、CIDR等の環境依存の解釈には頼らない。プロキシはコンテナから到達できるURLにする。`127.0.0.1`はコンテナ自身を指す。

proxy build argsはDockerfileで`ARG`や永続`ENV`へ再宣言せず、イメージへ残さない。ベースイメージのpullはDocker daemonの通信なので、必要ならWSL側のDocker daemonにも既存の方法でプロキシを設定する。ビルド環境の通信経路はDocker Engine側の管理に従う。Composeのサービスに追加ネットワークは作らない。

社内CAが必要なら既存のCA配布方法を使う。Pythonには`SSL_CERT_FILE`、Gitには`GIT_SSL_CAINFO`を設定できる。Chromiumの信頼ストアには別途CAを導入する。TLS検証を無効にする設定は設けていない。

## OpenCodeの設定を手動で追加する場合

[opencode.example.jsonc](../opencode.example.jsonc)の`mcp`を既存の`opencode.jsonc`へ追加する。既存のモデル設定や外部通信制限を上書きしない。ポートを変えた場合は接続URLも変える。

このサーバー側にモデルの設定や認証情報は不要です。

```sh
opencode mcp list
```

OpenCode内で`personal-poc`の接続を確認し、「最新のスクリーンショットを表示して」と依頼する。プロキシを利用するOpenCode側では`no_proxy`に`127.0.0.1,localhost`を含める。MCPサーバーの`.env`がOpenCode本体へ自動適用されるわけではない。

## ツールと使い方

引数の細部と既定値はMCPのツールスキーマ・日本語docstringでも参照できる。ファイルパスは各保存先からの相対パスを指定する。絶対パス、`..`、`.git`、シンボリックリンク経由の読み書きは受け付けない。

### スクリーンショット・画像

| ツール | 主な引数と用途 |
| --- | --- |
| `screenshot_list` | `limit=10`。新しい順にファイル名・相対パス・保存日時・画像サイズを返す |
| `screenshot_get` | `path`。指定画像を返す |
| `screenshot_latest` | 引数なし。最新画像を返す |
| `artifact_list` | 生成した画像のパス、寸法、更新日時を一覧する |
| `image_redact` | `source`、`path`、`regions`。指定した範囲を黒く塗り、別のPNGに保存する |
| `image_get` | `source`、`path`。Windows画像や生成画像を返す |
| `image_annotate` | `source`、`path`、`marks`。矩形・番号・ラベルを別画像に保存する |

`source`は`"screenshots"`または`"artifacts"`。画像取得ツールは説明テキストとMCPの`ImageContent(image/png)`を返す。`saved_at_jst`はファイルの更新時刻を日本時間へ変換したもの。撮影日時の専用メタデータではないため、コピーした画像の撮影日時とは異なる場合がある。常時監視はしない。

```json
{
  "source": "screenshots",
  "path": "Screenshot 2026-11-16 090000.png",
  "marks": [
    {"x": 100, "y": 160, "width": 240, "height": 80, "number": 1, "label": "保存", "color": "#e53935"}
  ]
}
```

黒塗りは `{"source":"screenshots","path":"snip.png","regions":[{"x":20,"y":50,"width":180,"height":30}]}` のように指定します。元画像は残ります。加工後の画像を目視で確認し、共有時は加工後のパスだけを使ってください。

座標は画像左上からのピクセル単位。枠が画像を超える場合はエラーにする。日本語ラベル用にNoto CJKを同梱する。元画像は残し、生成先は`artifacts`とする。画像を戻す際はRGBのPNGへ変換する。巨大な全体画像はOpenCodeの画像上限に達することがあるので、その場合は要素か表示範囲を撮る。

### Gitへの知識保存

| ツール | 主な引数と用途 |
| --- | --- |
| `repo_list` | 登録したリポジトリIDと用途を確認する |
| `repo_sync` | `repo`。初回clone、以後はfast-forwardだけで更新する |
| `repo_files` | `repo`、`directory="."`、`limit=300`。ファイルを一覧する |
| `repo_search` | `repo`、`text`、`limit=100`。固定文字列を検索する |
| `repo_read` | `repo`、`path`。UTF-8の本文を取得する |
| `repo_image` | `repo`、`path`。保存済みの画像をMCP画像コンテンツで取得する |
| `repo_write` | `repo`、`path`、`content`、任意の`sources`。本文を置き換え、参照元を記録する |
| `repo_copy_image` | `repo`、`source`、`path`、`destination`。画像をassets等へコピーする |
| `repo_delete` | `repo`、`path`。1ファイルだけを削除する |
| `repo_status` | `repo`。変更とstage済み差分の概要を確認する |
| `repo_diff` | `repo`、`paths`、`staged=false`。指定ファイルの差分を取得する |
| `repo_commit` | `repo`、`paths`、`message`、`push=true`。指定ファイルだけをcommitし、pushする |
| `repo_push` | `repo`。ローカルコミットを再送する |

`repo_sync`を呼んでから既存のREADMEや構造を読む。既存構造がなければMarkdown、索引のREADME、`assets/`を使う。構造を決めたり参照内容を要約したりする処理はMCPに入れない。社内Wikiの既存MCPから取得した情報をOpenCodeが整理し、`repo_write`へ渡す。

`sources`には参照元URLや資料の保存場所を文字列配列で渡せる。本文末尾へ「参照元」を追記するだけで、参照内容は取得しない。既存文書の上書き前には`repo_read`で確認する。

```json
{
  "repo": "knowledge",
  "path": "notes/playwright.md",
  "content": "# Playwrightの調査メモ\n\nOpenCodeが整理した本文。\n",
  "sources": ["https://playwright.dev/python/docs/intro", "社内資料の保存場所"]
}
```

`repo_commit.paths`は今回変更したファイルを明示する。既にstage済みの変更があれば停止する。他の未stage変更をまとめてコミットしない。`repo_diff`には未追跡ファイルの本文が出ないため、`repo_read`で確認する。設定ブランチへ直接pushしてよく、ブランチ省略時はcloneした既定ブランチへ保存する。force push、競合の自動解消、勝手なstashやresetは行わない。

pushだけが失敗してもローカルコミットは残る。`repo_status`で確認し、必要なら`repo_push`を呼ぶ。競合、stageの解除、ブランチ設定変更後の既存コピーの整理などは、`docker compose exec mcp sh`から人が確認する。認証値はGitのURLや設定へ書き込まず、`GIT_ASKPASS`経由で渡す。GitのstderrはMCPへ返さず、操作名と終了コードを返す。

### 日報・メモの履歴

| ツール | 主な引数と用途 |
| --- | --- |
| `daily_current` | `repo`。作業コピーの現在本文、HEAD、変更状態を返す |
| `daily_history` | `repo`、`start`、`end`、`limit=100`、`clock="committer"` |
| `daily_changes` | `daily_history` と同じ期間の指定で、追加行と削除行をまとめて取得する。既定10件、最大30件 |
| `daily_diff` | `repo`、`commit`。指定SHAで行われた日報の変更 |
| `daily_at` | `repo`、`commit`。指定SHA時点の日報本文 |

`daily_file`を持つリポジトリを選ぶ。参照前に`repo_sync`を呼ぶとリモートの最新を取得する。履歴は設定ファイルの変更コミットを対象とし、本文やメッセージの書式には依存しない。ファイルの改名追跡は行わない。期間は`YYYY-MM-DD`で、開始日の00:00から終了日翌日の00:00未満までをJSTで比較する。

```json
{"repo": "daily", "start": "2026-11-01", "end": "2026-11-16", "clock": "committer"}
```

`author_at_jst`はGitの作者日時、`committer_at_jst`はコミットを記録した日時。リベースや取り込みなどで異なることがある。実際の作業日を表す`work_date`は推定せず`null`で返す。OpenCodeがメッセージ・本文・差分を読んで判断する。日報には複数日の予定・会議・メモが混在していてよい。

`daily_changes` はMarkdownチェックボックスの状態も返します。`checked` はチェック済みならtrue、未チェックならfalse、通常の行ならnullです。削除行は完了と見なしません。1コミット当たり50行、1行当たり500文字までです。省略があれば該当コミットの `truncated` がtrueになるので、`daily_diff` で全文を確認してください。

`daily_diff`は通常は親との差分、マージは第1親との差分、最初のコミットは空ツリーとの差分を返す。`daily_at`は4〜40桁のコミットSHAを受け付ける。本文全文とメッセージはそのまま返す。小規模な1ファイル運用を想定し、履歴を列挙してから日時で絞る。

### ブラウザ操作とマニュアル作成

| ツール | 主な引数と用途 |
| --- | --- |
| `browser_navigate` | `url`。HTTP(S)へ移動する |
| `browser_snapshot` | `max_chars=15000`。本文と操作対象のselectorを取得する |
| `browser_wait` | `selector` の表示または非表示を待つ。`state` は `visible` または `hidden` |
| `browser_click` | `selector`。一意の要素をクリックする |
| `browser_fill` | `selector`、`value`。入力欄を置き換える |
| `browser_fill_secret` | `selector`、`env_name`。許可済み環境変数の秘密値を入力する |
| `browser_select` | `selector`、`values`。selectのoption valueを選ぶ |
| `browser_key` | `key`、任意の`selector`。Enter、Tab等を送る |
| `browser_scroll` | `x=0`、`y=600`。ページをスクロールする |
| `browser_boxes` | `selector`。要素のviewport座標とページ座標を取得する |
| `browser_screenshot` | `mode="viewport"`、任意の`selector`・`highlight_selectors`・`mask_selectors` |
| `browser_save_auth` | Cookie等の認証状態を保存する |
| `browser_close` | Chromiumを終了する |

新規のheadless Chromiumをコンテナ内で起動し、1つのコンテキストと操作ページを保持する。Windowsの既存Chromeやログイン状態は使わない。`browser_snapshot`のselectorは次のsnapshotや画面更新まで使える。CSSやPlaywrightのselectorも指定できる。複数要素に一致するとPlaywrightがエラーにする。iframe、ポップアップ、多タブの切り替えを専用に管理するツールは、このPoCには設けていない。

`mode`は`viewport`、`full_page`、`element`。`element`だけは`selector`が必要。`highlight_selectors`を指定すると撮影直前に位置を取得し、指定順の番号枠を付ける。表示範囲外の枠は切り詰め、画像と重ならなければ付けない。`device_scale_factor=1`なのでCSS座標と画像ピクセルは同じ縮尺になる。撮影後の画像には`image_annotate`で短いラベルも追加できる。

```json
{"mode": "viewport", "highlight_selectors": ["#save", "#next"]}
```

顧客名などを隠す場合は `mask_selectors` に対象を指定してください。注釈を付ける前の保存画像にも黒塗りが入ります。撮影前に一致する要素がなければ停止します。ページの内容が変化する場合は、保存画像を必ず確認してください。黒塗りの対象は画像だけです。URLやページ本文は別途確認してください。

### 手順書を作る

`repo_sync` で保存先を同期し、`browser_screenshot` や `image_redact` で必要な画像を用意します。`artifact_list` でパスを確認し、`manual_create` に次の形式で渡します。

```json
{
  "repo": "knowledge",
  "directory": "manuals/save",
  "title": "保存方法",
  "steps": [
    {"instruction": "編集画面を開きます。"},
    {"instruction": "保存ボタンを押します。", "image": "annotated-0123456789ab.png"}
  ]
}
```

新規フォルダに `README.md` と `assets/step-02.png` を作ります。最大50手順で、画像は省略できます。既存フォルダへの上書きや自動送信はしません。`repo_read` と `repo_image` で内容を確認したら、返された `paths` を `repo_commit` に渡せます。ローカルだけに保存する場合は `push=false` を指定してください。

### ログインが必要なサイト

`.env` で `INTRANET_USERNAME` と `INTRANET_PASSWORD` を設定し、`INTRANET_ORIGIN` に入力を許可するサイトを指定します。たとえばログイン画面が `https://login.example.internal/signin` なら、`INTRANET_ORIGIN=https://login.example.internal` とします。HTTPSのホスト名と必要な場合はポートまでを指定し、パスは含めません。

変数ごとに入力先を分ける場合は `INTRANET_ORIGIN` を空欄にし、`config/config.toml` の `browser.secret_envs` と `browser.secret_origins` に変数名と入力先を登録します。

```toml
[browser.secret_origins]
INTRANET_USERNAME = ["https://login.example.internal"]
INTRANET_PASSWORD = ["https://login.example.internal"]
```

`browser_fill_secret` は入力欄があるフレームのオリジンを照合します。信頼できるサイトだけを登録してください。ログイン後に`browser_save_auth`を呼ぶとCookie・localStorage・IndexedDBを保存し、次回の起動時に読み込む。更新されたセッションを残したい場合は改めて保存する。

保存ファイルは`/data/browser/auth.json`で、Gitや画像の保存先と分けている。ツールから認証ファイルの本文は取得できない。ログアウト時はサイトでログアウト後に状態を保存するか、ブラウザを閉じて保存ファイルを人が削除する。sessionStorageや端末証明書、Windows統合認証、対話的MFAをすべて引き継ぐ機能ではない。必要なら[Playwrightの認証状態](https://playwright.dev/python/docs/auth)に対応したstorage stateを人が用意する。ログイン後の画面本文や画像自体には秘密情報が表示される場合があるので、保存する画面を選ぶ。

### 制限付き外部検索

`search_terms`で公開語の登録内容を確認し、`external_search(term_ids, limit=5)`を呼ぶ。人が登録した語だけを組み合わせる。未登録値は送信しない。社内名・質問文・ログをqueryとして渡す引数はない。検索先はTavilyの一般Web検索で、GitHubやWikipedia内だけの検索ではない。

利用前に契約内容と上限を確認してください。自動再試行や別サービスへの切り替えはしない。[選定資料と公式出典](search-services.md)を参照。

## 基本動作を確認する

初期設定の確認はホスト側で行います。全ツールの確認は外部通信を遮断したコンテナ内で行います。

```sh
python3 scripts/test_setup.py
docker build -t opencode-poc-mcp:check .
docker run --rm --network none --shm-size=1g opencode-poc-mcp:check python -m scripts.smoke
docker run --rm --network none --shm-size=1g opencode-poc-mcp:check python -m scripts.test_console
```

確認用コンテナ内で一時的なHTTPS Git接続先・操作ページ・検索APIを起動し、実際のStreamable HTTP接続から全ツールを呼ぶ。`--network none`でもコンテナ内のloopbackで動く。通常サービスのネットワークを変更する操作ではない。既存のGitea・保存画像・認証情報は使わない。

確認内容はMCP initializeとtools/list、全ツールの呼び出し、PNGの復号、HTTPS Basicでのclone・commit・push、指定外のファイルがコミットされないこと、JSTの期間と作者/記録日時の違い、画像の別保存、Chromiumの操作と認証状態の再利用、公開語からのAPI送信、未登録語・範囲外パス・参照専用repoの拒否。Tavily実APIでの検索結果取得やWSL固有のマウントは別確認とする。

実施結果と未確認の範囲は[検証記録](verification.md)を参照。利用先では、Snipping Toolの実画像、実Gitea、実Tavilyキー、OpenCodeの画像表示をそれぞれ一度確認する。
