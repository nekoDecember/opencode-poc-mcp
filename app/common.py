"""設定、時刻、保存範囲の確認。"""

import os
from datetime import datetime
from pathlib import Path
import tomllib
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")


def load_config() -> dict:
    """既存の設定を優先し、環境変数に明示された値だけを上書きする。"""
    path = Path(os.environ.get("MCP_CONFIG") or "/config/config.toml")
    if not os.environ.get("MCP_CONFIG") and not path.exists():
        path = Path(__file__).resolve().parents[1] / "config/config.example.toml"
    with path.open("rb") as f:
        config = tomllib.load(f)

    repos = config.setdefault("repositories", {})
    for name in ("knowledge", "daily"):
        prefix = name.upper()
        url = os.getenv(f"{prefix}_REPO_URL", "").strip()
        if name not in repos and url:
            repos[name] = {"writable": name == "knowledge", "username_env": "GITEA_USERNAME",
                           "password_env": "GITEA_PASSWORD"}
        if name not in repos:
            continue
        spec = repos[name]
        if url:
            spec["url"] = url
        if branch := os.getenv(f"{prefix}_REPO_BRANCH", "").strip():
            spec["branch"] = branch
        if name == "daily":
            if daily := os.getenv("DAILY_FILE", "").strip():
                spec["daily_file"] = daily
            elif url:
                spec.setdefault("daily_file", "daily.md")
        elif directory := os.getenv("KNOWLEDGE_DOCS_DIR", "").strip():
            spec["docs_dir"] = directory

    for field in ("author_name", "author_email"):
        if value := os.getenv("MCP_GIT_" + field.upper(), "").strip():
            config["git"][field] = value

    if origin := os.getenv("INTRANET_ORIGIN", "").strip():
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or not parsed.hostname or "@" in parsed.netloc
                or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise ValueError("INTRANET_ORIGINにはパスや認証情報を含まないHTTPSのオリジンを指定してください。")
        # ブラウザが返すオリジンと同じ形式にそろえる。
        host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
        port = "" if parsed.port in (None, 443) else f":{parsed.port}"
        allowed = config["browser"].setdefault("secret_origins", {})
        for key in ("INTRANET_USERNAME", "INTRANET_PASSWORD"):
            allowed[key] = [f"https://{host}{port}"]
    return config


def inside(root: Path, relative: str, *, allow_root: bool = False) -> Path:
    """絶対パス、範囲外、.git、シンボリックリンク経由のアクセスを拒否する。"""
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or any(p.casefold() == ".git" for p in rel.parts):
        raise ValueError("保存範囲内の相対パスを指定してください。.gitと..は指定できません。")
    root = root.resolve()
    target = root / rel
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("シンボリックリンクは扱いません。")
    if not target.resolve().is_relative_to(root) or (target == root and not allow_root):
        raise ValueError("保存範囲外または空のパスです。")
    return target


def iso_jst(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, JST).isoformat()


def normalize_proxy_env() -> None:
    """Python/Git/子プロセスで、小文字優先の同じproxy値を使う。"""
    for key in ("http_proxy", "https_proxy", "no_proxy"):
        value = os.environ.get(key) or os.environ.get(key.upper(), "")
        if value:
            os.environ[key] = os.environ[key.upper()] = value
