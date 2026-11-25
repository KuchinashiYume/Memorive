"""ui/integrated/shared/words.js: every row has its English and Japanese, and no wording leads to another text.

A wording that is itself a Chinese text of the tables, with another meaning, would turn into that text when the language is
changed back (shared/app.js takes the text on the page as Chinese when it knows it)."""
import json
import re
from pathlib import Path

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
        assert re.search(r"[一-鿿]", zh), zh
    for zh, en, ja in patterns:
        parts = sorted(re.findall(r"\{(\d)[#tbw*]?\}", zh))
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
