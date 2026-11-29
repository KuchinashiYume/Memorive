import json
from pathlib import Path
import shutil

import pytest
from memorive.desktop.settings.expression_packs import ExpressionPacks, FORMAT, PackError


@pytest.mark.parametrize("change", ["invalid", "other_id", "missing_picture", "drops_picture", "stable"])
def test_replacement_checks_staged_files_before_recycling_active_copy(tmp_path, monkeypatch, change):
    removed = []
    def recycle(path):
        removed.append(path.name)
        path.rename(tmp_path / "recycled")

    packs = ExpressionPacks(tmp_path / "builtin", tmp_path / "user", tmp_path / "choice.json", recycle)
    source = tmp_path / "source"
    source.mkdir()
    manifest = source / "pack.json"
    original = {"format": FORMAT, "id": "local", "name": "Old", "looks": {"idle": "old"}}
    manifest.write_text(json.dumps(original), encoding="utf8")
    assert packs.install(source)["active"] == "local"
    choice = packs.choice_path.read_bytes()
    installed = packs.user_root / "local" / "pack.json"
    before = installed.read_bytes()

    proposed = dict(original, name="New", looks={"idle": {"image": "face.png"}})
    manifest.write_text(json.dumps(proposed), encoding="utf8")
    (source / "face.png").write_bytes(b"synthetic")
    copy = shutil.copyfile
    def changed_copy(src, dest):
        if Path(src) == manifest and change != "stable":
            if change == "invalid":
                manifest.write_bytes(b"{")
            else:
                changed = dict(proposed)
                if change == "other_id":
                    changed["id"] = "edited"
                elif change == "drops_picture":
                    changed["looks"] = {"idle": "edited"}
                else:
                    changed["looks"] = {"idle": {"image": "other.png"}}
                manifest.write_text(json.dumps(changed), encoding="utf8")
        return copy(src, dest)
    monkeypatch.setattr(shutil, "copyfile", changed_copy)
    if change == "stable":
        assert packs.install(source)["installed"] == "local"
        assert removed == ["local"] and packs.active()["name"] == "New"
        assert packs.picture("local", "face.png") == (b"synthetic", "image/png")
    else:
        try:
            packs.install(source)
        except PackError as exc:
            assert exc.code in {"PACK_JSON_INVALID", "PACK_FILE_MISSING"}, "replacement manifest not checked"
        else:
            pytest.fail("replacement manifest not checked")
        assert not removed and installed.read_bytes() == before
        assert packs.choice_path.read_bytes() == choice and packs.active()["name"] == "Old"
    assert sorted(p.name for p in packs.user_root.iterdir()) == ["local"]
