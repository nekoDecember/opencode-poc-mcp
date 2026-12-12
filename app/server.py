"""MCPの窓口。python -m app.serverでStreamable HTTPを起動する。"""

import asyncio
from contextlib import asynccontextmanager
import logging
import os
import shutil
from typing import Literal
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount
import uvicorn

from .browser import Browser
from .common import inside, load_config, normalize_proxy_env
from .console import ManagedMCP
from .documents import Documents
from .images import FORMATS, Images, Mark, Region
from .manual import Step, create_manual
from .repositories import Repositories
from .search import Search

normalize_proxy_env()
config = load_config()
images = Images(config)
repos = Repositories(config)
documents = Documents(config, repos)
browser = Browser(config, images)
search = Search(config)
browser_lock = asyncio.Lock()


# Docker内は全インターフェース、ホスト側はComposeで127.0.0.1に限定する。
# セッション状態はブラウザ1個だけで保持する。複数workerにはしない。
mcp = ManagedMCP("opencode-poc", directory=documents.db.parent / "admin",
              host=config["server"]["host"], port=config["server"]["port"],
              stateless_http=True, json_response=True,
              instructions="mcp_statusで利用状況を確認できます。資料検索にはdocs_searchを使います。外部検索は公開語に限ります。")


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request):
    return JSONResponse({"status": "ok"})


def bounded(value: int, maximum: int) -> int:
    if not 1 <= value <= maximum:
        raise ValueError(f"1〜{maximum}で指定してください。")
    return value


@mcp.tool()
async def mcp_status() -> dict:
    """設定済みの機能、作業コピー、資料索引の状態を確認する。外部接続や認証のテストは行わない。"""
    git = {}
    for name, spec in config.get("repositories", {}).items():
        git[name] = {"configured": repos.configured(name),
                     "cloned": (repos.root / name / ".git").is_dir(),
                     "writable": bool(spec.get("writable")), "daily": bool(spec.get("daily_file")),
                     "credentials_set": all(bool(os.getenv(spec[k])) for k in ("username_env", "password_env") if k in spec)}
    return {"screenshots_readable": os.access(images.roots["screenshots"], os.R_OK | os.X_OK),
            "artifacts_writable": os.access(images.roots["artifacts"], os.W_OK),
            "repositories": git, "documents": documents.status(),
            "external_search": {"enabled": search.config["enabled"],
                                "key_set": bool(os.getenv(search.config["api_key_env"]))},
            "browser_secret_origins_configured": any(
                browser.config.get("secret_origins", {}).get(key) and os.getenv(key)
                for key in browser.config.get("secret_envs", []))}


@mcp.tool()
async def docs_index(source: str = "local") -> dict:
    """手元の資料や同期済みのGit資料から検索用の索引を作る。資料の変更後に再実行する。"""
    # 読み取り専用マウントの索引作成中も管理画面やヘルスチェックに応答する。
    if source == "local":
        return await asyncio.to_thread(documents.index, source)
    return documents.index(source)


@mcp.tool()
async def docs_search(terms: list[str], sources: list[str] | None = None, limit: int = 5) -> dict:
    """指定した語句をすべて含む節を資料から探す。日本語やAPI名を1〜6個指定。出典と抜粋を返す。外部送信なし。"""
    return documents.search(terms, sources, bounded(limit, 30))


@mcp.tool()
async def docs_read(result_id: str) -> dict:
    """検索結果のIDから該当する節の全文を読む。"""
    return documents.read(result_id)


@mcp.tool()
async def screenshot_list(limit: int = 10) -> dict:
    """Snipping Toolの保存画像を新しい順で返す。limitは1〜100。時刻は保存ファイルのmtime(JST)。"""
    return {"images": images.recent(bounded(limit, 100))}


@mcp.tool()
async def screenshot_get(path: str) -> list:
    """保存先からの相対pathを指定し、画像本体・ファイル名・保存日時を返す。"""
    return images.content(images.path("screenshots", path), "screenshots")


@mcp.tool()
async def screenshot_latest() -> list:
    """Snipping Toolで保存した最新の画像を取得する。"""
    recent = images.recent(1)
    if not recent:
        raise ValueError("保存画像がありません。Snipping Toolの自動保存先を確認してください。")
    return images.content(images.path("screenshots", recent[0]["path"]), "screenshots")


@mcp.tool()
async def artifact_list(limit: int = 10) -> dict:
    """撮影、注釈、黒塗りで作成した画像の相対パス、時刻、寸法を新しい順に返す。"""
    return {"images": images.recent(bounded(limit, 100), "artifacts")}


@mcp.tool()
async def image_redact(source: Literal["screenshots", "artifacts"], path: str, regions: list[Region]) -> list:
    """指定矩形を不透明な黒で塗ったPNGを別保存して返す。元画像は残る。"""
    output = images.redact(images.path(source, path), regions)
    return images.content(output, "artifacts")


@mcp.tool()
async def image_get(source: Literal["screenshots", "artifacts"], path: str) -> list:
    """Windows画像またはブラウザ・加工画像を、画像本体とメタデータで返す。"""
    return images.content(images.path(source, path), source)


@mcp.tool()
async def image_annotate(source: Literal["screenshots", "artifacts"], path: str, marks: list[Mark]) -> list:
    """左上を原点とする画像ピクセル座標の矩形・番号・短いラベルを重ね、別保存して画像を返す。"""
    original = images.path(source, path)
    output = images.annotate(original, marks)
    return images.content(output, "artifacts", original=images.metadata(original, source))


@mcp.tool()
async def manual_create(repo: str, directory: str, title: str, steps: list[Step]) -> dict:
    """新規フォルダに手順書と選んだ生成画像を保存する。既存ファイルの上書き、コミット、送信は行わない。"""
    return create_manual(repos, images, repo, directory, title, steps)


@mcp.tool()
async def repo_list() -> dict:
    """選べるリポジトリID、ブランチ、書き込み可否、日報ファイルを返す。認証値は返さない。"""
    return {name: {key: spec.get(key) for key in ("branch", "writable", "daily_file")}
            for name, spec in config.get("repositories", {}).items()}


@mcp.tool()
async def repo_sync(repo: str) -> dict:
    """登録済みrepoをcloneまたはfast-forwardする。既存の未コミット変更や競合があれば停止する。"""
    return repos.sync(repo)


@mcp.tool()
async def repo_files(repo: str, directory: str = ".", limit: int = 300) -> dict:
    """repo内の相対directoryにあるファイルを一覧する。.gitは扱わない。limitは1〜10000。"""
    return repos.files(repo, directory, bounded(limit, 10000))


@mcp.tool()
async def repo_search(repo: str, text: str, limit: int = 100) -> dict:
    """テキストファイルを固定文字列で検索し、パス・行番号・原文を返す。外部送信しない。"""
    if not text:
        raise ValueError("検索する文字列を指定してください。")
    return repos.search(repo, text, bounded(limit, 1000))


@mcp.tool()
async def repo_read(repo: str, path: str) -> dict:
    """repo内の相対pathにあるUTF-8ファイルをそのまま返す。"""
    return {"repo": repo, "path": path, "text": repos.read(repo, path)}


@mcp.tool()
async def repo_image(repo: str, path: str) -> list:
    """repo内の既存assets等のPNG・JPEG・WebPを、画像コンテンツとして取得する。"""
    root = repos.path(repo)
    target = inside(root, path)
    if target.suffix.lower() not in FORMATS:
        raise ValueError("PNG、JPEG、WebPを指定してください。")
    return images.content(target, "repository", root=root, repo=repo)


@mcp.tool()
async def repo_write(repo: str, path: str, content: str, sources: list[str] | None = None) -> dict:
    """UTF-8本文を書き込む。sourcesは参照URL・資料の場所で、末尾にMarkdownの参照元として追記する。"""
    if sources:
        content = content.rstrip() + "\n\n## 参照元\n\n" + "".join(f"- {source}\n" for source in sources)
    return repos.write(repo, path, content)


@mcp.tool()
async def repo_copy_image(repo: str, source: Literal["screenshots", "artifacts"], path: str, destination: str) -> dict:
    """画像を選択repoの相対destinationへコピーする。通常はassets/ファイル名を指定する。"""
    repos.writable(repo)
    original = images.path(source, path)
    target = inside(repos.path(repo), destination)
    if target.suffix.lower() != original.suffix.lower():
        raise ValueError("画像と同じ拡張子を指定してください。")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(original, target)
    return {"repo": repo, "path": destination, "bytes": target.stat().st_size}


@mcp.tool()
async def repo_delete(repo: str, path: str) -> dict:
    """repo内の指定ファイルだけを削除する。ディレクトリの一括削除はしない。コミットは別操作。"""
    repos.writable(repo)
    inside(repos.path(repo), path).unlink()
    return {"deleted": path}


@mcp.tool()
async def repo_status(repo: str) -> dict:
    """ブランチ、作業中の変更、stage済み変更の概要を返す。"""
    return repos.status(repo)


@mcp.tool()
async def repo_diff(repo: str, paths: list[str], staged: bool = False) -> dict:
    """指定ファイルのGit差分を返す。新規の未追跡ファイル本文はrepo_readで確認する。"""
    if not paths:
        raise ValueError("ファイルを指定してください。")
    for path in paths:
        inside(repos.path(repo), path)
    return {"diff": repos.run(repo, "diff", *(["--cached"] if staged else []), "--", *paths)}


@mcp.tool()
async def repo_commit(repo: str, paths: list[str], message: str, push: bool = True) -> dict:
    """今回変更したファイルpathsだけをコミットする。push既定はtrue。既定ブランチへの直接保存も可能。"""
    if push and "repo_push" in mcp.disabled:
        raise ValueError("Gitへの送信が無効です。手元に保存する場合はpush=falseを指定してください。")
    return repos.commit(repo, paths, message, push)


@mcp.tool()
async def repo_push(repo: str) -> dict:
    """ローカルコミットを設定ブランチへpushする。前のpush失敗時もこの操作で送れる。forceは使わない。"""
    return repos.push(repo)


@mcp.tool()
async def daily_current(repo: str) -> dict:
    """設定した日報ファイルの現在の本文を返す。最新化する場合は先にrepo_syncを呼ぶ。"""
    path = repos.daily_path(repo)
    return {"path": path, "text": repos.read(repo, path), "branch": repos.branch(repo),
            "head": repos.run(repo, "rev-parse", "HEAD").strip(), "status": repos.run(repo, "status", "--short")}


@mcp.tool()
async def daily_history(repo: str, start: str, end: str, limit: int = 100,
                        clock: Literal["committer", "author"] = "committer") -> dict:
    """JSTの開始日〜終了日(YYYY-MM-DD、両端含む)で履歴を返す。clockはGit日時の選択であり作業日ではない。"""
    return repos.history(repo, start, end, bounded(limit, 1000), clock)


@mcp.tool()
async def daily_changes(repo: str, start: str, end: str, limit: int = 10,
                        clock: Literal["committer", "author"] = "committer") -> dict:
    """JST期間内の日報の追加・削除行とチェック状態をSHA付きで返す。最大30コミット。省略時はdaily_diffで補う。"""
    return repos.changes(repo, start, end, bounded(limit, 30), clock)


@mcp.tool()
async def daily_at(repo: str, commit: str) -> dict:
    """SHAで指定したコミット時点の日報本文と、Gitのauthor/committer日時・メッセージを返す。"""
    return repos.daily_at(repo, commit)


@mcp.tool()
async def daily_diff(repo: str, commit: str) -> dict:
    """SHAで指定した日報変更を返す。通常は親との差分、マージは第1親、初回は空ツリーとの差分。"""
    return repos.daily_diff(repo, commit)


@asynccontextmanager
async def browser_page():
    async with browser_lock:
        yield await browser.get_page()


@mcp.tool()
async def browser_navigate(url: str) -> dict:
    """新しいChromiumでHTTP(S)のURLへ移動する。認証値を含むURLは使えない。"""
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("認証情報を含まないHTTP(S) URLを指定してください。")
    async with browser_page() as page:
        response = await page.goto(url, wait_until="domcontentloaded")
        return {"url": page.url, "status": response.status if response else None, "title": await page.title()}


@mcp.tool()
async def browser_snapshot(max_chars: int = 15000) -> dict:
    """ページ本文と表示中の操作対象を返す。返されたselectorでクリック・入力する。入力値自体は列挙しない。"""
    async with browser_lock:
        return await browser.snapshot(bounded(max_chars, 100000))


@mcp.tool()
async def browser_wait(selector: str, state: Literal["visible", "hidden"] = "visible",
                       timeout_ms: int = 10000) -> dict:
    """保存完了の表示や読み込み中表示の消失を待つ。タイムアウトは最大30秒。"""
    async with browser_page() as page:
        await page.locator(selector).wait_for(state=state, timeout=bounded(timeout_ms, 30000))
        return {"state": state}


@mcp.tool()
async def browser_click(selector: str) -> dict:
    """Playwright/CSS selectorで一意に選んだ要素をクリックする。"""
    async with browser_page() as page:
        await page.locator(selector).click()
        return {"url": page.url}


@mcp.tool()
async def browser_fill(selector: str, value: str) -> dict:
    """入力欄やcontenteditableをvalueで置き換える。秘密情報にはbrowser_fill_secretを使う。"""
    async with browser_page() as page:
        await page.locator(selector).fill(value)
        return {"filled": True}


@mcp.tool()
async def browser_fill_secret(selector: str, env_name: str) -> dict:
    """設定で許可した環境変数の秘密値を入力する。ツール引数・返却値に秘密値を含めない。"""
    if env_name not in config["browser"].get("secret_envs", []):
        raise ValueError("許可されていない環境変数名です。")
    value = os.environ.get(env_name)
    if not value:
        raise ValueError("秘密値が未設定です。")
    async with browser_page() as page:
        try:
            allowed = browser.config.get("secret_origins", {}).get(env_name, [])
            # 入力先の要素と同じフレームを確認する。遷移で要素が消えた場合は別の要素へ再試行しない。
            if not isinstance(allowed, list) or not allowed:
                raise ValueError("browser.secret_originsにこの変数の入力先を登録してください。")
            element = await page.locator(selector).element_handle()
            frame = await element.owner_frame()
            if not frame or await frame.evaluate("location.origin") not in allowed:
                raise ValueError("この画面への秘密値の入力は許可されていません。")
            await element.fill(value)
        except PlaywrightError:
            raise ValueError("秘密値を入力できません。selectorとページの状態を確認してください。") from None
        return {"filled": True}


@mcp.tool()
async def browser_select(selector: str, values: list[str]) -> dict:
    """select要素をoptionのvalueで選ぶ。単一選択も1件の配列にする。"""
    async with browser_page() as page:
        return {"selected": await page.locator(selector).select_option(values)}


@mcp.tool()
async def browser_key(key: str, selector: str | None = None) -> dict:
    """Enter、Tab、Control+Aなどを送る。selector省略時は現在フォーカス中の対象へ送る。"""
    async with browser_page() as page:
        if selector:
            await page.locator(selector).press(key)
        else:
            await page.keyboard.press(key)
        return {"pressed": key}


@mcp.tool()
async def browser_scroll(x: int = 0, y: int = 600) -> dict:
    """ページをx/yピクセルだけスクロールする。負数で逆方向。実際の移動後座標を返す。"""
    async with browser_page() as page:
        await page.evaluate("p => {scrollBy(p.x,p.y)}", {"x": x, "y": y})
        return await page.evaluate("({x:scrollX,y:scrollY})")


@mcp.tool()
async def browser_boxes(selector: str) -> dict:
    """要素位置をviewport座標とページ座標で返す。撮影時はdevice_scale_factor=1。"""
    async with browser_lock:
        return await browser.boxes(selector)


@mcp.tool()
async def browser_screenshot(mode: Literal["viewport", "full_page", "element"] = "viewport",
                             selector: str | None = None, highlight_selectors: list[str] | None = None,
                             mask_selectors: list[str] | None = None) -> list:
    """表示範囲・全体・要素を撮影する。mask_selectorsを黒塗りして保存し、highlight_selectorsの順に番号枠を付ける。"""
    async with browser_lock:
        return await browser.screenshot(mode, selector, highlight_selectors or [], mask_selectors or [])


@mcp.tool()
async def browser_save_auth() -> dict:
    """現在のcookie・localStorage・IndexedDBを設定先に保存し、次回起動時に再利用する。状態本体は返さない。"""
    async with browser_lock:
        return await browser.save_state()


@mcp.tool()
async def browser_close() -> dict:
    """Chromiumを終了する。認証を残す場合は先にbrowser_save_authを呼ぶ。"""
    async with browser_lock:
        await browser.close()
        return {"closed": True}


@mcp.tool()
async def search_terms() -> dict:
    """人が設定した公開語IDと語句、検索対象と上限を返す。登録を変更するツールはない。"""
    return search.terms()


@mcp.tool()
async def external_search(term_ids: list[str], limit: int = 5) -> dict:
    """登録済みの公開語IDだけを組み合わせ、Tavily公式APIで一般Web検索する。自由文は受け付けない。"""
    return await search.search(term_ids, limit)


# FastMCPのツールlifespanはstateless時にはリクエスト単位になる。
# ChromiumはASGIアプリのlifespanで保持し、別のツール呼び出しへ状態を引き継ぐ。
http_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():
        try:
            yield
        finally:
            await browser.close()


app = Starlette(routes=[*mcp.routes(mcp_status, docs_index), Mount("/", app=http_app)], lifespan=lifespan)


if __name__ == "__main__":
    # HTTPライブラリのINFOログにはURLが出る。通常は必要な警告だけにする。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(app, host=config["server"]["host"], port=config["server"]["port"])
