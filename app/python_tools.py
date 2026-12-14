"""管理者が登録した信頼済みの関数を呼び出す。子プロセスはセキュリティ境界ではない。"""
import ast
import asyncio
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile

from mcp.types import TextContent, Tool
from pydantic import ConfigDict, ValidationError, create_model

TYPES = {t.__name__: t for t in (str, int, float, bool, list, dict)}
LIMIT = 1024 * 1024


class PythonTool:
    def __init__(self, code):
        if not isinstance(code, str) or len(code) > 32000:
            raise ValueError("コードは32,000文字以内で入力してください。")
        try:
            tree = ast.parse(code)
            compile(tree, "<tool>", "exec")
        except SyntaxError as exc:
            raise ValueError(f"{exc.lineno}行目の構文を確認してください。{exc.msg}") from None
        except (RecursionError, OverflowError, UnicodeError):
            raise ValueError("コードを読み取れません。") from None
        if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
            raise ValueError("def で始まる関数を1つ入力してください。import は関数内に書いてください。")
        fn = tree.body[0]
        desc = ast.get_docstring(fn)
        if not desc or not desc.strip():
            raise ValueError("関数の先頭にツールの説明を三重引用符で書いてください。")
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,63}", fn.name):
            raise ValueError("関数名は英字で始まる半角英数字と下線の64文字以内にしてください。")
        args = fn.args
        if fn.decorator_list or args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs:
            raise ValueError("デコレーターや特殊な引数を外してください。")
        fields = {}
        defaults = [None] * (len(args.args) - len(args.defaults)) + args.defaults
        for arg, default in zip(args.args, defaults):
            if not isinstance(arg.annotation, ast.Name) or arg.annotation.id not in TYPES:
                raise ValueError(f"{arg.arg} の型に str、int、float、bool、list、dict のいずれかを指定してください。")
            if arg.arg.startswith("_") or not arg.arg.isidentifier():
                raise ValueError("引数名の先頭に下線は使えません。")
            kind = TYPES[arg.annotation.id]
            value = ...
            if default is not None:
                try:
                    value = ast.literal_eval(default)
                    json.dumps(value, allow_nan=False)
                except (ValueError, TypeError, RecursionError):
                    raise ValueError("初期値にはJSONで表せる定数を指定してください。") from None
                if type(value) is not kind:
                    raise ValueError(f"{arg.arg} の初期値と型が一致しません。")
            fields[arg.arg] = (kind, value)
        try:
            self.inputs = create_model("Arguments", __config__=ConfigDict(extra="forbid", strict=True), **fields)
            self.tool = Tool(name=fn.name, description=desc, inputSchema=self.inputs.model_json_schema())
        except Exception as exc:
            raise ValueError("引数名または初期値を変更してください。") from exc
        self.code = code

    async def run(self, arguments):
        try:
            values = self.inputs.model_validate(arguments).model_dump()
        except ValidationError as exc:
            raise ValueError("引数を確認してください。" + str(exc.errors(include_input=False))) from None
        payload = json.dumps([self.code, self.tool.name, values], allow_nan=False).encode()
        if len(payload) > LIMIT:
            raise ValueError("引数が大きすぎます。")
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as output:
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-I", str(Path(__file__).with_name("tool_runner.py").resolve()),
                cwd=work, env={"PATH": os.defpath, "TZ": "Asia/Tokyo"}, start_new_session=True,
                stdin=asyncio.subprocess.PIPE, stdout=output, stderr=asyncio.subprocess.DEVNULL)
            try:
                await asyncio.wait_for(proc.communicate(payload), timeout=10)
            except asyncio.TimeoutError:
                raise ValueError("実行時間が10秒を超えました。") from None
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()
            output.seek(0)
            data = output.read(LIMIT + 1)
            if proc.returncode or len(data) > LIMIT:
                raise ValueError("実行に失敗したか、出力が1MBを超えました。")
            response = json.loads(data)
            if "error" in response:
                raise ValueError(response["error"])
            return [TextContent(type="text", text=response["text"])]
