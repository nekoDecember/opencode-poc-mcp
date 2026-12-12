"""コンテナ内で.envの設定と既存TOMLの優先順位を確認する。外部接続は行わない。"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.common import load_config


def main():
    with TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True):
        default = load_config()
        assert default["repositories"]["daily"]["daily_file"] == "daily.md"
        old = Path(temp) / "legacy.toml"
        old.write_text(Path("config/config.example.toml").read_text().replace("daily.md", "old.md"))
        os.environ.update(MCP_CONFIG=str(old), DAILY_FILE="", GITEA_PASSWORD="fixture-password")
        assert load_config()["repositories"]["daily"]["daily_file"] == "old.md"
        os.environ.update(KNOWLEDGE_REPO_URL="https://example.invalid/notes.git", KNOWLEDGE_DOCS_DIR="notes",
                          DAILY_REPO_URL="https://example.invalid/work.git", DAILY_REPO_BRANCH="work",
                          DAILY_FILE="日報.md", INTRANET_ORIGIN="https://Login.example.invalid:443/",
                          MCP_GIT_AUTHOR_NAME="Fixture", MCP_GIT_AUTHOR_EMAIL="fixture@example.invalid")
        cfg = load_config()
        daily, notes = cfg["repositories"]["daily"], cfg["repositories"]["knowledge"]
        assert daily["url"] == os.environ["DAILY_REPO_URL"] and not daily["writable"]
        assert daily["branch"] == "work" and daily["daily_file"] == "日報.md"
        assert notes["url"] == os.environ["KNOWLEDGE_REPO_URL"] and notes["docs_dir"] == "notes"
        assert cfg["git"]["author_name"] == "Fixture" and "fixture-password" not in repr(cfg)
        assert cfg["browser"]["secret_origins"]["INTRANET_PASSWORD"] == ["https://login.example.invalid"]
        assert "old.md" in old.read_text()
        for invalid in ("http://example.invalid", "https://example.invalid/login", "https://name@example.invalid"):
            os.environ["INTRANET_ORIGIN"] = invalid
            try:
                load_config()
            except ValueError:
                continue
            raise AssertionError("不正な入力先が受理されました。")
        print("既定値、既存TOMLの保持、環境変数の優先順位、秘密値の入力先を確認しました。")


if __name__ == "__main__":
    main()
