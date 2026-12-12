"""選んだ生成画像と説明を、Git作業コピーの新規フォルダにまとめる。"""

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from pydantic import BaseModel, Field

from .common import inside
from .images import Images
from .repositories import Repositories


class Step(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    image: str | None = Field(default=None, description="artifact_listで確認できる生成画像の相対パス")


def create_manual(repos: Repositories, images: Images, repo: str, directory: str, title: str, steps: list[Step]):
    repos.writable(repo)
    root = repos.path(repo)
    folder = inside(root, directory)
    if folder.exists():
        raise ValueError("同名の保存先があります。新しいフォルダ名を指定してください。")
    if not 1 <= len(steps) <= 50 or not title.strip() or "\n" in title or "\r" in title:
        raise ValueError("1行のタイトルと1〜50件の手順を指定してください。")
    lines = [f"# {title.strip()}", ""]
    files = ["README.md"]
    # 同じファイルシステム上で準備してから公開する。失敗時は作業コピーに途中の画像を残さない。
    with TemporaryDirectory(dir=repos.root) as tmp:
        draft = Path(tmp) / "draft"
        draft.mkdir()
        for number, step in enumerate(steps, start=1):
            lines.extend([f"## 手順{number}", "", step.instruction.strip(), ""])
            if step.image:
                original = images.path("artifacts", step.image)
                images.metadata(original, "artifacts")
                name = f"assets/step-{number:02d}{original.suffix.lower()}"
                (draft / "assets").mkdir(exist_ok=True)
                shutil.copyfile(original, draft / name)
                files.append(name)
                lines.extend([f"![手順{number}の画面]({name})", ""])
        (draft / "README.md").write_text("\n".join(lines), encoding="utf-8")
        folder.parent.mkdir(parents=True, exist_ok=True)
        draft.rename(folder)
    return {"repo": repo, "paths": [(folder / name).relative_to(root).as_posix() for name in files],
            "committed": False}
