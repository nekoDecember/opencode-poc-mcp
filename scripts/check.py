"""稼働中のMCPに接続し、外部サービスには接続せず設定状況を確認する。"""

import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    async with streamablehttp_client("http://127.0.0.1:8000/mcp") as (read, write, _):
        async with ClientSession(read, write) as client:
            await client.initialize()
            print(f"MCP接続OK。ツール数は {len((await client.list_tools()).tools)} 件です。")
            result = await client.call_tool("mcp_status", {})
            if result.isError:
                raise RuntimeError("mcp_statusに失敗しました。イメージを再ビルドしてください。")
            status = result.structuredContent or json.loads(result.content[0].text)
            print(json.dumps(status, ensure_ascii=False, indent=2))
            if not status["screenshots_readable"]:
                raise RuntimeError("画像の保存先を読み取れません。マウント元の権限を確認してください。")


if __name__ == "__main__":
    asyncio.run(main())
