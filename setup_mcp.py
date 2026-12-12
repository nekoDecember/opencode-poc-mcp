"""WSL側の初期設定・起動・診断。Python 3.9以降の標準ライブラリだけで動く。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent


def create(path, text):
    if path.exists():
        print(f"既存の {path} を使います。")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        output.write(text)
    print(f"{path} を作成しました。")


def screenshots(users, requested):
    if requested:
        path = Path(requested).expanduser().resolve()
        if not path.is_dir():
            raise ValueError("--screenshots には既存のフォルダを指定してください。")
        return path
    candidates = set()
    for pattern in ("*/Pictures/Screenshots", "*/OneDrive*/Pictures/Screenshots",
                    "*/Pictures/スクリーンショット", "*/OneDrive*/画像/スクリーンショット"):
        candidates.update(p for p in users.glob(pattern) if p.is_dir() and os.access(p, os.R_OK | os.X_OK))
    if len(candidates) == 1:
        return candidates.pop()
    print("Windowsの保存先を特定できないため data/screenshots を使います。後で .env から変更できます。")
    path = ROOT / "data/screenshots"
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o755)
    return path


def init(args):
    if Path(".env").exists():
        print("既存の .env を使います。初回用の引数は適用しません。保存先、ネットワーク、ポートは .env で変更できます。")
    else:
        path = screenshots(Path("/mnt/c/Users"), args.screenshots)
        if any(c in str(path) for c in "'\r\n"):
            raise ValueError("保存先に改行やシングルクォートを含めないでください。")
        print(f"画像の読み取り先は {path} です。")
        env = Path(".env.example").read_text(encoding="utf-8").replace(
            "\nSCREENSHOT_HOST_DIR=\n", f"\nSCREENSHOT_HOST_DIR='{path}'\n")
        if not args.standalone:
            # 従来のヘルパーで初期化する場合は既存のネットワークを引き続き選ぶ。
            env = env.replace("# MCP_NETWORK_", "MCP_NETWORK_")
        if args.port is not None:
            if not 1 <= args.port <= 65535:
                raise ValueError("ポートは1〜65535で指定してください。")
            env = env.replace("MCP_PORT=8000", f"MCP_PORT={args.port}")
        create(Path(".env"), env)


def compose_command():
    if not shutil.which("docker"):
        raise ValueError("Docker EngineとCompose v2が必要です。")
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode == 0:
        return ["docker", "compose"]
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    raise ValueError("Docker Compose v2をインストールしてください。")


def prepare():
    compose = compose_command()
    subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, check=True)
    # 展開済みの環境変数には認証情報が含まれる。出力・保存しない。
    result = subprocess.run([*compose, "config", "--format", "json"], stdout=subprocess.PIPE, check=True)
    config = json.loads(result.stdout)
    service = config["services"]["mcp"]
    for mount in service["volumes"]:
        if mount["type"] == "bind":
            path = Path(mount["source"])
            if not path.is_dir():
                raise ValueError(f"マウント元を確認してください。{path}")
    for network in config["networks"].values():
        if network["name"] == "bridge_common" and not network.get("external"):
            raise ValueError("専用ネットワークにはMCP_NETWORK_NAMEでbridge_common以外の名前を付けてください。")
        if network.get("external"):
            if subprocess.run(["docker", "network", "inspect", network["name"]], capture_output=True).returncode:
                raise ValueError(f"{network['name']} がありません。単独で試す場合は .env のMCP_NETWORKの2行を削除してください。")
    port = int(service["ports"][0]["published"])
    url = f"http://127.0.0.1:{port}"
    snippet = Path("opencode.example.jsonc").read_text(encoding="utf-8").replace("http://127.0.0.1:8000", url)
    create(Path(f"data/opencode-{port}.json"), snippet)
    print(f"OpenCodeの設定に data/opencode-{port}.json の mcp を追加してください。接続先は {url}/mcp です。")
    return compose, url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "up", "doctor", "admin"])
    parser.add_argument("--screenshots", help="Windowsの画像保存先をWSLのパスで指定")
    parser.add_argument("--port", type=int, help="ホスト側のポート")
    parser.add_argument("--standalone", action="store_true", help="初回に専用のComposeネットワークを選ぶ")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    os.umask(0o077)
    os.chdir(ROOT)
    if args.action in ("up", "init"):
        init(args)
    if args.action == "init":
        return
    compose, url = prepare()
    if args.action == "admin":
        key = subprocess.check_output([*compose, "exec", "-T", "mcp", "cat", "/data/admin/key"], text=True).strip()
        print("このリンクは管理用です。他の人には共有しないでください。")
        print(f"{url}/admin#{key}")
        return
    if args.action == "up":
        subprocess.run([*compose, "up", "-d", "--build", "--wait", "--wait-timeout", "120"], check=True)
    subprocess.run([*compose, "ps"], check=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url + "/health", timeout=5) as response:
        if json.load(response).get("status") != "ok":
            raise ValueError("ヘルスチェックに失敗しました。")
    subprocess.run([*compose, "exec", "-T", "mcp", "python", "-m", "scripts.check"], check=True)
    print("管理画面のリンクは python3 setup_mcp.py admin で表示できます。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"確認が必要です。{error}")
