"""ui/integrated/shared/words.js: every row has its English and Japanese, and no wording leads to another text.

A wording that is itself a Chinese text of the tables, with another meaning, would turn into that text when the language is
changed back (shared/app.js takes the text on the page as Chinese when it knows it)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SHARED = Path(__file__).resolve().parents[1] / "ui" / "integrated" / "shared"
TEXT = r"'((?:[^'\\]|\\.)*)'"


def _plain(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def _rows() -> tuple[dict[str, tuple[str, str]], list[tuple[str, str, str]]]:
    source = (SHARED / "words.js").read_text(encoding="utf-8")
    exact = [tuple(map(_plain, row)) for row in re.findall(rf"^ {{4}}{TEXT}: \[{TEXT}, {TEXT}\],$", source, re.M)]
    patterns = [tuple(map(_plain, row)) for row in re.findall(rf"^ {{4,6}}\[{TEXT}, {TEXT}, {TEXT}\],$", source, re.M)]
    assert len(exact) == len({row[0] for row in exact}) > 500 and len(patterns) > 150
    assert len(exact) + len(patterns) == len(re.findall(r"^ {4,6}(?:'.*': \[|\[').*\],$", source, re.M))
    return {zh: (en, ja) for zh, en, ja in exact}, patterns


def test_every_row_is_in_both_languages_and_keeps_its_parts():
    exact, patterns = _rows()
    for zh, en, ja in [(zh, *row) for zh, row in exact.items()] + patterns:
        assert en.strip() and ja.strip(), zh
        assert not re.search(r"[㐀-鿿]", en), (zh, en)
        # a row of the labelled place is only its parts and a full-width mark
        assert re.search(r"[一-鿿]", zh) or re.fullmatch(r"(?:\{\d[#tbw*l]?\}|[：、；])+", zh), zh
    for zh, en, ja in patterns:
        parts = sorted(re.findall(r"\{(\d)[#tbw*l]?\}", zh))
        assert parts and sorted(re.findall(r"\{(\d)\}", en)) == sorted(re.findall(r"\{(\d)\}", ja)) == parts, zh


def test_no_wording_is_the_chinese_of_another_text():
    exact, _ = _rows()
    table = json.loads(re.search(r"const translations = Object\.freeze\((\{.*\})\);", (SHARED / "app.js").read_text(encoding="utf-8"))[1])
    english = {**table["en-US"], **{zh: row[0] for zh, row in exact.items()}}
    japanese = {**table["ja-JP"], **{zh: row[1] for zh, row in exact.items()}}
    wrong = {zh: ja for zh, ja in japanese.items() if ja != zh and ja in english and english[ja] != english.get(zh)}
    assert wrong == {}


def test_the_places_that_the_pages_name_exist():
    source = (SHARED / "words.js").read_text(encoding="utf-8")
    known = set(re.findall(r"^ {4}(\w+): \[$", source, re.M)) | set(re.findall(r"(\w+): '", re.search(r"SEPARATORS = \{(.*)\}", source)[1]))
    used = set()
    for path in SHARED.parent.rglob("*"):
        if path.suffix in (".js", ".html") and path.name != "words.js":
            text = path.read_text(encoding="utf-8")
            for value in re.findall(r"""data-words(?:-label)?="([\w ]+)"|dataset\.words(?:Label)? ?= ?'([\w ]+)'""", text):
                used.update("".join(value).split())
    assert used and used <= known, used - known
    assert known - used == {"toast"} - used


def test_the_settings_pages_that_texts_send_the_user_to_are_there():
    # The plugins, the messages, the research page's errors and the guide for agents name a page of the settings.
    root = SHARED.parents[2]
    markup = (SHARED.parent / "routes" / "settings" / "markup.html").read_text(encoding="utf-8")
    pages = set(re.findall(r'class="desktop-settings-category"[^\n]*?<strong>([^<]+)</strong>', markup))
    texts = [(root / name).read_text(encoding="utf-8") for name in (
        "integrations/shared/strings.js", "integrations/obsidian/memorive-companion/main.js",
        "source/memorive/platform/language/messages.py", "ui/integrated/routes/chat/base.js",
        "integrations/skills/memo-research/references/using-memorive.md")]
    named = [re.findall(r"设置 [→›] ([^→›」）)\n]+?)(?= [→›]|[」）)])", text) for text in texts]
    assert all(named) and set().union(*named) <= pages, set().union(*named) - pages


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_texts_with_parts_and_titles_of_the_user(tmp_path):
    app = (SHARED / "app.js").read_text(encoding="utf-8")
    table = next(line for line in app.splitlines() if line.lstrip().startswith("const translations = "))
    function = re.search(r"\n  const translated = \(source, language, place = ''\) => \{\n.*?\n  \};\n", app, re.S)[0]
    titles = ["今天 天气怎么样", "切换到暗色模式", "更新 arXiv 的论文", "来源：某篇论文", "精炼模型 怎么选", "状态：未知", "正在定位 a.pdf", "支持：某个观点", "收件箱 / 某篇"]
    cases = {  # (text, place): English
        ("行数 7 · 126 B", ""): "Lines 7 · 126 B",
        ("今天 09:05", ""): "Today 09:05",
        ("正在定位 a.pdf", "toast"): "Showing a.pdf",
        ("文献处理 · 从 03 继续 · 3/9 节点 · 2 份产物", "parts"): "Document processing · continues from 03 · 3/9 steps · 2 outputs",
        ("精炼模型  m\n异常原因  X", "inbox lines"): "Refinement model  m\nReason  X",
        ("将在分析前暂停", "node"): "Will pause before Analysis",
        ("某篇论文，已经结束，04:59 后移出当前任务", "task commas"): "某篇论文, finished, leaves Current tasks in 04:59",
        ("某篇论文，执行异常", "task commas"): "某篇论文, Execution Error",
        ("已经结束 · 已生成 9 份文件，待复核", "parts"): "Finished · 9 files made, awaiting review",
        ("正在执行 · 7/10", "parts"): "Running · 7/10",
        ("某篇论文，正在执行 · 7/10", "task commas parts"): "某篇论文, Running · 7/10",
        **{(title, ""): title for title in titles},
    }
    runner = tmp_path / "words.js"
    runner.write_text("const Memorive = {};\n" + (SHARED / "words.js").read_text(encoding="utf-8") + table + function
                      + f"console.log(JSON.stringify({json.dumps(list(cases), ensure_ascii=False)}.map(([s, p]) => translated(s, 'en-US', p))));\n", encoding="utf-8")
    out = subprocess.run([shutil.which("node"), str(runner)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    assert dict(zip(cases, json.loads(out.stdout))) == cases
