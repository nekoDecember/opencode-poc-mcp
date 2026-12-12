"""指定フォルダの資料だけをSQLiteへ索引化する。検索時は外部サービスを使わない。"""

from contextlib import closing
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .common import JST, inside
from .repositories import Repositories


def sections(text):
    """見出しで区切り、長い節は行番号を保ったまま分ける。"""
    heading, lines, start, size = "", [], 1, 0
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r"^#{1,6}\s+(.+)", line)
        if lines and (match or size + len(line) > 3000):
            yield heading, start, "\n".join(lines)
            lines, size, start = [], 0, number
        if match:
            heading = match[1][:200]
        while len(line) > 3000:
            yield heading, number, line[:3000]
            line = line[3000:]
        lines.append(line)
        size += len(line) + 1
    if lines:
        yield heading, start, "\n".join(lines)


class Documents:
    def __init__(self, config: dict, repos: Repositories):
        self.repos = repos
        self.directory = Path(config["paths"].get("documents", "/documents"))
        self.db = Path(config["paths"].get("index", "/data/documents.sqlite3"))
        self.sources = {"local": {"version": config.get("documents", {}).get("version", ""),
                                  "root": str(self.directory), "id": os.getenv("DOCS_HOST_DIR", "")}}
        for name, spec in config.get("repositories", {}).items():
            if "docs_dir" in spec:
                self.sources["git:" + name] = {"root": spec["docs_dir"], "url": spec["url"],
                                               "branch": spec.get("branch"), "version": spec.get("version", "")}

    def key(self, source):
        if source not in self.sources:
            raise ValueError("資料の登録先をmcp_statusで確認してください。")
        return sha256(repr((source, self.sources[source])).encode()).hexdigest()

    def connect(self):
        db = sqlite3.connect(self.db)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE IF NOT EXISTS catalog (source TEXT PRIMARY KEY, fingerprint TEXT,
                indexed_at_jst TEXT, revision TEXT, files INTEGER, sections INTEGER, skipped INTEGER);
            CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(
                path, heading, body, source UNINDEXED, line UNINDEXED, id UNINDEXED, tokenize='trigram');
        """)
        return db

    def status(self):
        with closing(self.connect()) as db:
            return {name: {"version": spec["version"], "index": dict(db.execute(
                "SELECT indexed_at_jst,revision,files,sections,skipped FROM catalog WHERE fingerprint=?",
                (self.key(name),)).fetchone() or {})} for name, spec in self.sources.items()}

    def index(self, source):
        key = self.key(source)
        revision = None
        root = self.directory
        if source != "local":
            repo = source[4:]
            self.repos.check_origin(repo)
            self.repos.check_branch(repo)
            root = inside(self.repos.path(repo), self.sources[source]["root"], allow_root=True)
            revision = self.repos.run(repo, "rev-parse", "HEAD").strip()
        if not root.is_dir():
            raise ValueError("資料フォルダを読み取れません。マウントとdocs_dirを確認してください。")
        files = count = skipped = 0
        total = 0

        def stop(error):
            raise error

        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM docs WHERE source=?", (source,))
            for base, dirs, names in os.walk(root, onerror=stop):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
                for name in names:
                    path = Path(base) / name
                    if name.startswith(".") or path.suffix.lower() not in {".md", ".mdx", ".txt", ".rst"}:
                        continue
                    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
                        skipped += 1
                        continue
                    total += path.stat().st_size
                    if total > 100_000_000 or files >= 10000:
                        raise ValueError("1件の登録先の上限は100MB、1万ファイルです。対象フォルダを絞ってください。")
                    try:
                        text = path.read_text(encoding="utf-8-sig")
                    except UnicodeDecodeError:
                        skipped += 1
                        continue
                    relative = path.relative_to(root).as_posix()
                    for heading, line, body in sections(text):
                        db.execute("INSERT INTO docs VALUES (?,?,?,?,?,?)",
                                   (relative, heading, body, source, line, uuid4().hex))
                        count += 1
                    files += 1
            db.execute("INSERT OR REPLACE INTO catalog VALUES (?,?,?,?,?,?,?)",
                       (source, key, datetime.now(JST).isoformat(), revision, files, count, skipped))
        return self.status()[source]

    def search(self, terms, sources, limit):
        terms = list(dict.fromkeys(t.strip() for t in terms))
        if not 1 <= len(terms) <= 6 or any(not 1 <= len(t) <= 100 or "\0" in t for t in terms):
            raise ValueError("1〜100文字の語句を1〜6個指定してください。")
        status = self.status()
        names = list(status) if sources is None else list(dict.fromkeys(sources))
        if not names or any(name not in status for name in names):
            raise ValueError("登録した資料を選んでください。")
        ready = [name for name in names if status[name]["index"]]
        pending = [name for name in names if name not in ready]
        if not ready:
            raise ValueError("先にdocs_indexで資料の索引を作ってください。")
        placeholders = ",".join("?" for _ in ready)
        where = [f"source IN ({placeholders})"]
        args = list(ready)
        # 長い語句はFTSのリテラル句にする。短い日本語は部分一致で補う。
        phrases = ['"' + t.replace('"', '""') + '"' for t in terms if len(t) >= 3]
        if phrases:
            where.append("docs MATCH ?")
            args.append(" AND ".join(phrases))
        for term in terms:
            if len(term) < 3:
                where.append("instr(lower(path || char(10) || heading || char(10) || body),lower(?)) > 0")
                args.append(term)
        rank = "bm25(docs, 3, 6, 1)" if phrases else "length(body)"
        sql = "SELECT * FROM docs WHERE " + " AND ".join(where) + f" ORDER BY {rank}, path, line LIMIT ?"
        with closing(self.connect()) as db:
            rows = db.execute(sql, [*args, limit + 1]).fetchall()
        hits = []
        for row in rows[:limit]:
            body = row["body"]
            pos = min((body.casefold().find(t.casefold()) for t in terms if t.casefold() in body.casefold()), default=0)
            offset = max(0, pos - 100)
            hits.append({k: row[k] for k in ("id", "source", "path", "line", "heading")} |
                        {"excerpt": body[offset:offset + 420]})
        return {"matches": hits, "truncated": len(rows) > limit, "not_indexed": pending,
                "searched": {name: status[name] for name in ready}}

    def read(self, result_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM docs WHERE id=?", (result_id,)).fetchone()
        if not row or not self.status().get(row["source"], {}).get("index"):
            raise ValueError("該当する節がありません。索引の更新後は再検索してください。")
        return dict(row)
