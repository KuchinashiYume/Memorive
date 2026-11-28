"""The paper id registry: which folder each paper_id is bound to, confirmed by a person. Used by
conversion and the card promotion of research recommendations.
"""
from __future__ import annotations

from pathlib import Path

from memorive.documents.processing.config import now_iso, root_for
from memorive.documents.processing.errors import DocumentProcessingError


class PaperIdRegistry:
    """{root(target)}/paper_id_registry.yaml, for people to read; a real vault's belongs in version
    control. ensure() raises when a paper_id is bound to another folder, for a person to tell them apart,
    never adding a suffix by import order. commit() binds after the files are written.
    """

    def __init__(self, target: str = "sandbox", path: Path | None = None):
        self.path = Path(path) if path else (root_for(target) / "paper_id_registry.yaml")
        self._data = self._load()

    def _load(self) -> dict:
        if self.path.exists():
            import yaml
            return yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        return {}

    def ensure(self, paper_id: str, folder: Path) -> None:
        bound = self._data.get(paper_id)
        # Only the folder's name is compared: the recorded path is the old one if the data folder moved.
        if bound and Path(bound.get("folder", "")).name != Path(folder).name:
            raise DocumentProcessingError(
                f"paper_id 碰撞:'{paper_id}' 已绑定 {bound['folder']};新目标 {folder} 不同。"
                "请人工消歧(如加 a/b 后缀)并经 registry 确认——不按导入顺序自动定。")

    def commit(self, paper_id: str, folder: Path, *, confirmed: bool = True) -> None:
        self._data[paper_id] = {
            "folder": str(folder), "confirmed": confirmed, "bound_at": now_iso()}
        import yaml
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            yaml.safe_dump(self._data, allow_unicode=True, sort_keys=True), encoding="utf-8")
