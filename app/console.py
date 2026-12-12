"""MCPと管理画面で同じツール一覧・実行許可を使う。"""

import json
from pathlib import Path
import secrets

from mcp.server.fastmcp import FastMCP
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

# 外部通信、作業コピーの更新、ブラウザ操作を伴わないものだけを明示する。
READ_ONLY = frozenset("""
mcp_status docs_search docs_read screenshot_list screenshot_latest screenshot_get artifact_list
image_get repo_list repo_files repo_search repo_read repo_image repo_status repo_diff
daily_current daily_history daily_changes daily_at daily_diff search_terms
""".split())

HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
           "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}


def configured(name, status):
    """未設定の機能をまとめて外すための判定。実サービスの疎通確認は行わない。"""
    repos = [r for r in status["repositories"].values() if r["configured"]]
    if name.startswith("daily_"):
        return any(r["daily"] for r in repos)
    if name in {"repo_write", "repo_copy_image", "repo_delete", "repo_commit", "repo_push", "manual_create"}:
        return any(r["writable"] for r in repos)
    if name.startswith("repo_"):
        return bool(repos)
    if name in {"external_search", "search_terms"}:
        return status["external_search"]["enabled"] and status["external_search"]["key_set"]
    if name == "browser_fill_secret":
        return status["browser_secret_origins_configured"]
    if name.startswith("screenshot_"):
        return status["screenshots_readable"]
    return True


class ManagedMCP(FastMCP):
    def __init__(self, *args, directory: Path, **kwargs):
        super().__init__(*args, **kwargs)
        directory.mkdir(exist_ok=True, parents=True)
        self.policy_file = directory / "disabled.json"
        self.disabled = set()
        if self.policy_file.exists():
            values = json.loads(self.policy_file.read_text())
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values) or "mcp_status" in values:
                raise ValueError("管理設定の形式を確認してください。")
            self.disabled = set(values)
        self.key = secrets.token_urlsafe(32)
        path = directory / "key"
        path.touch(mode=0o600)
        path.chmod(0o600)
        path.write_text(self.key)
        self.revision = secrets.token_hex(12)

    async def list_tools(self):
        return [tool for tool in await super().list_tools() if tool.name not in self.disabled]

    async def call_tool(self, name, arguments):
        if name in self.disabled:
            raise ValueError("このツールは管理画面で無効になっています。")
        return await super().call_tool(name, arguments)

    def routes(self, status, index):
        template = Path(__file__).resolve().parents[1] / "opencode.example.jsonc"
        opencode = json.loads(template.read_text())["mcp"]

        async def asset(request):
            name = request.path_params.get("file", "index.html")
            if name not in ("index.html", "console.js", "console.css"):
                return JSONResponse({}, status_code=404)
            return FileResponse(Path(__file__).with_name("static") / name, headers=HEADERS)

        async def api(request):
            def error(message, code=400):
                return JSONResponse({"error": message}, status_code=code, headers=HEADERS)

            if request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
                return error("管理画面は同じPCで開いてください。", 403)
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return error("別のサイトからは操作できません。", 403)
            auth = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(auth, ("Bearer " + self.key).encode()):
                return error("管理用リンクを取得し直してください。", 401)

            tools = await super(ManagedMCP, self).list_tools()
            names = {tool.name for tool in tools}
            if request.method == "POST":
                if request.headers.get("content-type") != "application/json":
                    return error("JSON形式で指定してください。")
                try:
                    change = await request.json()
                except ValueError:
                    return error("設定を読み取れません。")
                if not isinstance(change, dict) or change.get("revision") != self.revision:
                    return error("別の画面で設定が変わりました。再読み込みしてください。", 409)
                if "source" in change:
                    if "docs_index" in self.disabled or not isinstance(change["source"], str):
                        return error("資料の索引作成を有効にしてください。", 403)
                    try:
                        await index(change["source"])
                    except ValueError as exc:
                        return error(str(exc))
                    except OSError:
                        return error("資料の読み取り権限と保存先を確認してください。")
                else:
                    items = change.get("disabled")
                    if not isinstance(items, list) or not all(isinstance(n, str) and n in names for n in items):
                        return error("登録済みのツールを選んでください。")
                    if "mcp_status" in items:
                        return error("診断機能は常に有効です。")
                    disabled = set(items)
                    tmp = self.policy_file.with_suffix(".tmp")
                    tmp.write_text(json.dumps(sorted(disabled)))
                    tmp.replace(self.policy_file)
                    self.disabled = disabled
                    self.revision = secrets.token_hex(12)

            current = await status()
            return JSONResponse({
                "status": current, "revision": self.revision, "opencode": opencode,
                "tools": [{"name": t.name, "description": t.description, "schema": t.inputSchema,
                           "configured": configured(t.name, current), "enabled": t.name not in self.disabled,
                           "read": t.name in READ_ONLY} for t in tools],
            }, headers=HEADERS)

        return [Route("/admin/api", api, methods=["GET", "POST"]), Route("/admin", asset),
                Route("/admin/", asset), Route("/admin/{file}", asset)]
