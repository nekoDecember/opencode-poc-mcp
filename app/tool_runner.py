"""信頼済みPythonツールの実行専用プロセス。"""
import contextlib
import json
import resource
import sys


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (8, 9))
    resource.setrlimit(resource.RLIMIT_FSIZE, (2 ** 20, 2 ** 20))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 2 ** 20, 512 * 2 ** 20))
    code, name, args = json.load(sys.stdin)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            namespace = {"__name__": "custom_tool"}
            exec(compile(code, "<tool>", "exec"), namespace)
            value = namespace[name](**args)
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, allow_nan=False)
        json.dump({"text": text}, sys.stdout, ensure_ascii=False)
    except Exception as exc:
        json.dump({"error": f"{type(exc).__name__}: {str(exc)[:500]}"}, sys.stdout)


if __name__ == "__main__":
    main()
