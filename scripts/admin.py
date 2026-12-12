#!/usr/bin/env python3
"""端末で明示的に呼ばれたときだけ、現在の管理用リンクを表示する。"""

import os
from pathlib import Path

if __name__ == "__main__":
    port = int(os.environ.get("MCP_PORT") or 8000)
    key = Path("/data/admin/key").read_text().strip()
    if not key:
        raise SystemExit("サーバーの起動後にもう一度実行してください。")
    print("管理用リンクを他の人に共有しないでください。")
    print(f"http://127.0.0.1:{port}/admin#{key}")
