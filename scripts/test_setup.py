"""ホスト側で実行する初期設定の確認。Docker Engineは使わない。"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup_mcp as setup


def main():
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        users = base / "Users"
        original = users / "利用者/OneDrive - Example/Pictures/Screenshots"
        original.mkdir(parents=True)
        assert setup.screenshots(users, None) == original
        (users / "別の利用者/Pictures/Screenshots").mkdir(parents=True)
        root = setup.ROOT
        setup.ROOT = base
        assert setup.screenshots(users, None) == base / "data/screenshots"
        for name in (".env.example", "config/config.example.toml", "setup_mcp.py", "compose.yaml", "opencode.example.jsonc"):
            (base / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(root / name, base / name)
        (base / "docs").mkdir()
        (base / "screenshots").mkdir()

        def run_setup(*args):
            subprocess.run([sys.executable, str(base / "setup_mcp.py"), "init", *args], check=True)

        def check_compose(standalone, images=original, port="18491"):
            raw = subprocess.check_output([*setup.compose_command(), "config", "--format", "json"], cwd=base)
            config = json.loads(raw)
            network = config["networks"]["bridge_common"]
            assert network.get("external", False) != standalone
            assert network["name"] == ("opencode-poc-mcp_private" if standalone else "bridge_common")
            service = config["services"]["mcp"]
            assert service["ports"][0]["published"] == port
            assert service["ports"][0]["host_ip"] == "127.0.0.1"
            binds = {v["target"]: v for v in service["volumes"] if v["type"] == "bind"}
            assert all(v["read_only"] for v in binds.values())
            assert Path(binds["/screenshots"]["source"]).resolve() == images.resolve()
            assert "/documents" in binds
            assert Path(binds["/config"]["source"]).resolve() == (base / "config").resolve()
            assert all(Path(v["source"]).is_dir() for v in binds.values())

        env = base / ".env"
        config = base / "config/config.toml"
        shutil.copyfile(base / ".env.example", env)
        check_compose(True, base / "screenshots", "8000")
        assert not config.exists()
        env.rename(base / "default.env")
        run_setup("--port", "18491", "--screenshots", str(original))
        assert env.stat().st_mode & 0o777 == 0o600
        check_compose(False)
        env.rename(base / "original.env")
        run_setup("--standalone", "--screenshots", str(original), "--port", "18491")
        check_compose(True)
        env.write_text(env.read_text() + "\n# preserved\n")
        assert not config.exists()
        config.write_text((base / "config/config.example.toml").read_text() + "\n# preserved\n")
        run_setup("--standalone")
        assert all(p.read_text().endswith("# preserved\n") for p in (env, config))
        print("初期設定、画像フォルダ判定、既存設定の保持、両方のCompose構成を確認しました。")


if __name__ == "__main__":
    main()
