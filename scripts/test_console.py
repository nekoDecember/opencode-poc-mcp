"""管理画面の結合テスト。通信先は一時サーバーだけ。docker run --network noneで実行する。"""

import asyncio
import json
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8000"


@contextmanager
def service(root):
    env = {**os.environ, "MCP_CONFIG": str(root / "config.toml"), "NO_PROXY": "*", "no_proxy": "*"}
    log = root / "service.log"
    with log.open("a") as stream:
        proc = subprocess.Popen([sys.executable, "-m", "app.server"], env=env, stdout=stream, stderr=stream)
        try:
            with httpx.Client(trust_env=False) as http:
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError(log.read_text())
                    try:
                        if http.get(BASE + "/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.1)
                else:
                    raise RuntimeError("起動を確認できません。")
            yield (root / "admin/key").read_text()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


async def check(key):
    async with httpx.AsyncClient(base_url=BASE, trust_env=False) as http:
        assert (await http.get("/admin/api")).status_code == 401
        http.headers["Authorization"] = "Bearer " + key
        api = (await http.get("/admin/api")).json()
        assert len(api["tools"]) == 45
        payload = {"disabled": ["repo_push"], "revision": api["revision"]}
        assert (await http.post("/admin/api", json=payload, headers={"Origin": "https://example.org"})).status_code == 403
        for invalid in (["mcp_status"], ["unknown"], 12):
            assert (await http.post("/admin/api", json=dict(payload, disabled=invalid))).status_code == 400
        async with streamablehttp_client(BASE + "/mcp") as (read, write, _):
            async with ClientSession(read, write) as client:
                await client.initialize()
                assert len((await client.list_tools()).tools) == 45
                assert (await http.post("/admin/api", json=payload)).is_success
                assert (await http.post("/admin/api", json=payload)).status_code == 409
                assert len((await client.list_tools()).tools) == 44
                assert (await client.call_tool("repo_push", {"repo":"knowledge"})).isError
                args = {"repo":"knowledge","paths":["file"],"message":"test"}
                result = await client.call_tool("repo_commit", args)
                assert result.isError and "push=false" in result.content[0].text
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page(viewport={"width": 1350, "height": 900}, locale="ja-JP")
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror",lambda e: errors.append(str(e)))
            async def capture(name):
                if output := os.getenv("SMOKE_PREVIEW_DIR"):
                    await page.screenshot(path=str(Path(output) / (name + ".png")), animations="disabled")

            await page.goto(BASE + "/admin")
            await page.wait_for_selector("#login")
            await capture("login")
            await page.goto(BASE + "/admin/#" + key)
            await page.wait_for_selector("#rows .row")
            assert "#" not in page.url
            assert await page.locator("#enabled").inner_text() == "44"
            assert await page.locator("button[aria-label=mcp_status]").is_disabled()
            await capture("console")
            await page.click("#add-python")
            example = await page.input_value("#python-code")
            await page.fill("#python-code",example.replace("count_chars","mcp_status"))
            await page.click("#register-python")
            await page.wait_for_selector("#python-error:has-text('同じ名前')")
            await page.fill("#python-code",example)
            await page.click("#register-python")
            await page.wait_for_selector(".name:has-text('count_chars')")
            async with streamablehttp_client(BASE + "/mcp") as (read, write, _):
                async with ClientSession(read, write) as client:
                    await client.initialize()
                    assert len((await client.list_tools()).tools) == 45
                    answer = await client.call_tool("count_chars", {"text":"あいう"})
                    assert not answer.isError and answer.content[0].text == "3", answer
                    assert (await client.call_tool("count_chars", {})).isError
                    await page.click('[role=switch][aria-label=count_chars]')
                    await page.click("#save")
                    await page.wait_for_selector("#save:disabled")
                    assert (await client.call_tool("count_chars", {"text":"A"})).isError
            await page.click(".name:has-text('count_chars')")
            page.once("dialog",lambda dialog: dialog.accept())
            await page.get_by_text("ツールを削除",exact=True).click()
            await page.wait_for_selector(".name:has-text('count_chars')",state="detached")
            await page.locator("#categories button").first.click()
            await page.emulate_media(color_scheme="dark")
            await capture("dark")
            await page.emulate_media(reduced_motion="reduce")
            await page.locator('[data-page="settings"]').click()
            await capture("settings")
            # Chromiumのブラウザ内ファイルを使い、利用者の設定には触れない。
            await page.evaluate("""async () => {
              window.testFile = await (await navigator.storage.getDirectory()).getFileHandle("opencode.jsonc",{create:true});
              window.showOpenFilePicker = async () => [testFile];
              window.writeTest = async text => {
                const writer = await testFile.createWritable();
                await writer.write(text);
                await writer.close();
              };
            }""")
            original = '{"other":{"mcp":{}},/*comment*/"mcp":{"servers":{\n// keep\n"first":{"url":"https://example.org"},},},}'
            await page.evaluate("text => writeTest(text)",original)
            await page.click("#pick-config")
            await page.wait_for_selector("#registered:has-text('first')")
            await page.fill("#server-source","https://example.com/mcp")
            assert await page.input_value("#server-name") == "example-com"
            await page.fill("#server-name","first")
            assert await page.is_disabled("#save-server")
            await page.fill("#server-name","second")
            await page.click("#save-server")
            await page.wait_for_selector("#registered:has-text('second')")
            saved = await page.evaluate("async () => (await testFile.getFile()).text()")
            assert '/*comment*/' in saved and '// keep' in saved and '"second"' in saved and '"first"' in saved
            await page.click("#use-personal")
            await page.evaluate("() => writeTest('{}')")
            await page.click("#save-server")
            await page.wait_for_selector("#server-result:has-text('選び直し')")
            assert await page.evaluate("async () => (await testFile.getFile()).text()") == "{}"
            await page.click("#new-config")
            await page.fill("#server-source",'{"mcpServers":{"demo":{"command":"npx","args":["test"],"env":{"KEY":"value"}}}}')
            async with page.expect_download() as download:
                await page.click("#save-server")
            path = await (await download.value).path()
            assert json.loads(path.read_text())["mcp"]["servers"]["demo"] == {
                "type":"local","command":["npx","test"],"environment":{"KEY":"value"}}
            await page.fill("#server-source","javascript:alert(1)")
            assert await page.is_disabled("#save-server")
            await page.click("#clear-server")

            await page.locator('[data-page="tools"]').click()
            await page.emulate_media(reduced_motion="no-preference")
            await page.emulate_media(color_scheme="light")
            await page.locator('[role=switch][aria-label=docs_read]').click()
            assert await page.locator("#enabled").inner_text() == "43"
            await page.locator('[role=switch][aria-label=docs_read]').click()
            assert await page.locator("#enabled").inner_text() == "44"
            assert await page.locator("#save").is_disabled()
            await page.get_by_role("button", name="画像・手順書").click()
            assert await page.locator("#rows .row").count() == 8
            await page.locator("#query").fill("黒塗り")
            assert await page.locator("#rows .row").count() == 1
            await page.locator(".name").click()
            await page.wait_for_selector("dialog[open]")
            await page.locator("#detail").get_by_label("閉じる").click()
            await page.wait_for_selector("dialog[open]",state="hidden")
            await page.locator("#rows .switch").click()
            await page.locator("#reset").click()
            assert await page.locator("#save").is_disabled()
            await page.locator("#query").fill("")
            await page.locator('[data-page="docs"]').click()
            await page.locator("#sources button").click()
            await page.get_by_text("索引を更新",exact=True).wait_for()
            await page.locator('[data-page="settings"]').click()
            assert await page.locator("#endpoint").inner_text() == BASE + "/mcp"
            snippet = json.loads(await page.locator("#snippet").inner_text())
            assert snippet["mcp"]["servers"]["personal-poc"]["url"] == BASE + "/mcp"
            await page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE)
            await page.get_by_label("OpenCodeの設定をコピー").click()
            await page.get_by_text("コピーしました。", exact=True).wait_for()
            assert json.loads(await page.evaluate("navigator.clipboard.readText()")) == snippet
            await page.locator('[data-page="tools"]').click()
            await page.set_viewport_size({"width":390,"height":844})
            await page.locator("#notice").wait_for(state="hidden")
            await page.get_by_role("button", name="画像・手順書").click()
            await capture("mobile")
            await page.get_by_role("button", name="システム",exact=False).click()
            assert await page.locator("#rows .row").count() == 1
            await page.get_by_role("button", name="画像・手順書").click()
            for width in (320, 375, 768, 820, 980, 1024):
                await page.set_viewport_size({"width": width, "height": 844})
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            await page.set_viewport_size({"width":390,"height":844})
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            await page.locator("#preset").select_option("configured")
            assert await page.locator("#enabled").inner_text() == "23"
            await page.locator("#preset").select_option("all")
            assert await page.locator("#enabled").inner_text() == "45"
            await page.locator("#preset").select_option("readonly")
            await page.locator("#apply").click()
            await page.wait_for_selector("#pending",state="hidden")
            await page.reload()
            await page.wait_for_selector("#rows .row")
            await page.locator("#filter").select_option("off")
            assert await page.locator("#rows .row").count() == 24
            await page.get_by_role("button", name="画像・手順書").click()
            assert await page.locator("#rows .row").count() == 3
            await page.locator("#logout").click()
            await page.wait_for_selector("#login")
            assert not errors, errors
            await browser.close()
        updated = (await http.get("/admin/api")).json()
        assert all(t["enabled"] == t["read"] for t in updated["tools"])
        assert (await http.post("/admin/api",json={"source":"local","revision":updated["revision"]})).status_code == 403


def main():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "documents").mkdir()
        (root / "documents/guide.md").write_text("テスト")
        (root / "screenshots").mkdir()
        s = Path("config/config.example.toml").read_text().replace("/data/", f"{root}/")
        s = s.replace("/screenshots",f"{root}/screenshots").replace("[paths]",f'[paths]\nindex="{root}/index.db"\ndocuments="{root}/documents"')
        (root / "config.toml").write_text(s)
        with service(root) as key:
            asyncio.run(check(key))
            with httpx.Client(base_url=BASE, trust_env=False, headers={"Authorization":"Bearer "+key}) as http:
                change = {"action":"add","code":"def persisted(n: int = 1):\n    '数を返す。'\n    return n",
                          "revision":http.get("/admin/api").json()["revision"]}
                assert http.post("/admin/api",json=change).is_success
        with service(root) as new_key:
            assert new_key != key
            with httpx.Client(base_url=BASE, trust_env=False) as http:
                assert http.get("/admin/api", headers={"Authorization":"Bearer "+key}).status_code == 401
                data = http.get("/admin/api", headers={"Authorization":"Bearer "+new_key}).json()
                assert all(t["enabled"] == t["read"] for t in data["tools"] if not t["custom"])
                assert any(t["name"] == "persisted" and t["custom"] for t in data["tools"])
                assert data["status"]["documents"]["local"]["index"]["files"] == 1
        assert key not in (root / "service.log").read_text()
        print("管理画面の認証、検索、切り替え、直接実行の拒否、競合、索引、再起動、モバイル表示を確認しました。")


if __name__ == "__main__":
    main()
