"""Copy or publication failure must leave an agent's previous skill usable and retryable."""
from pathlib import Path

import pytest
from memorive.research.workspace import skill_install


def image(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("previous", [False, True])
@pytest.mark.parametrize("failure", ["partial_copy", "publish"])
def test_partial_install_is_never_visible(tmp_path, monkeypatch, previous, failure):
    shipped = tmp_path / "shipped"
    shipped.mkdir()
    (shipped / "SKILL.md").write_bytes(b"new instructions")
    (shipped / "helper.py").write_bytes(b"new helper")
    home, settings = tmp_path / "synthetic-home", tmp_path / "settings"
    skills = home / ".codex" / "skills"
    target = skills / "memo-research"
    skills.mkdir(parents=True)
    if previous:
        target.mkdir()
        (target / "SKILL.md").write_bytes(b"user instructions")
        (target / "extra.txt").write_bytes(b"user supplement")
    original = image(target)
    subject = skill_install.SkillTargets(shipped, settings, home)
    real_copy, real_rename = skill_install.shutil.copytree, Path.rename
    def copy(src, dest, *args, **kwargs):
        if Path(src) != shipped:
            return real_copy(src, dest, *args, **kwargs)
        if failure == "partial_copy" or Path(dest) == target:
            Path(dest).mkdir()
            (Path(dest) / "SKILL.md").write_bytes(b"incomplete")
            raise OSError("synthetic install failure")
        return real_copy(src, dest, *args, **kwargs)
    def rename(staged, dest):
        if failure == "publish" and dest == target:
            raise OSError("synthetic install failure")
        return real_rename(staged, dest)
    with monkeypatch.context() as patch:
        patch.setattr(skill_install.shutil, "copytree", copy)
        patch.setattr(Path, "rename", rename)
        with pytest.raises(OSError, match="synthetic install failure"):
            subject.install(agent="codex")
    actual = (target.exists(), image(target), sorted(p.name for p in skills.iterdir()))
    expected = (previous, original, ["memo-research"] if previous else [])
    assert actual == expected
    reply = subject.install(agent="codex")
    assert image(target) == image(shipped) and reply["agents"][0]["state"] == "current"
    backups = list((settings / "skill_backups").glob("*/memo-research"))
    assert [image(p) for p in backups] == ([original] if previous else [])
