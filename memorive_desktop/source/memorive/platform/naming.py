"""How a paper's files and folders are named: pure string functions for document processing, card
distillation, the library, the folder policy and research recommendations.
documents/processing/registration.py decides ids that collide.
- Paper id: DOC_<16 hex of the PDF's sha256>, the same whichever way the PDF came in.
- Short name (what people read; the user can change it): the first author's family name and the year,
  then a short title.
- disk_name: the folder name a short name will give. Folders keep their present names until the
  library finds a paper's files through its manifest, not by folder name.
"""
from __future__ import annotations

import re

# Windows forbids these; ':' and '/' too, which sanitize_title replaces instead.
_ILLEGAL_REMOVE = set('\\*?"<>|')
TITLE_MAX = 60


def sanitize_title(title: str) -> str:
    title = title.replace(":", " -").replace("/", "_")
    title = "".join(c for c in title if c not in _ILLEGAL_REMOVE)
    return re.sub(r"\s+", " ", title).strip()


def truncate_title(title: str, limit: int = TITLE_MAX) -> str:
    """The card keeps the full title."""
    if len(title) <= limit:
        return title
    cut = title[:limit].rsplit(" ", 1)[0].rstrip()
    return (cut or title[:limit].rstrip()) + "…"


def display_title(title: str) -> str:
    return truncate_title(sanitize_title(title))


# ── short names ──

SHORT_TITLE_MAX = 60  # UTF-16 units of the short title in a short name
_SUBTITLE = re.compile(r"\s*(?::|：|\s—\s|—|\s-\s|\s–\s)\s*")
_CJK = re.compile(r"[\u3000-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def utf16_length(text: str) -> int:
    """Length as Windows counts it in a path: UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def _cut(text: str, limit: int, mark: str = "") -> str:
    if utf16_length(text) <= limit:
        return text
    room = limit - utf16_length(mark)
    kept, used = [], 0
    for character in text:
        size = utf16_length(character)
        if used + size > room:
            break
        kept.append(character)
        used += size
    cut = "".join(kept)
    if not _CJK.search(cut) and " " in cut and not text[len(cut):len(cut) + 1].isspace():
        word = cut.rsplit(" ", 1)[0]
        if utf16_length(word) >= room // 2:
            cut = word
    return cut.rstrip() + mark


def family_name(creators) -> str:
    """The first author's family name as Zotero holds it (lastName, or an institution's name), an author
    before an editor. "" when none is structured: an older companion sent only display strings.
    """
    if not isinstance(creators, list):
        return ""
    people = [c for c in creators if isinstance(c, dict)]
    authors = [c for c in people if c.get("creatorType", "author") == "author"] or people
    for creator in authors:
        name = " ".join(str(creator.get("lastName") or creator.get("name") or "").split())
        if name:
            return name
    return ""


def publication_year(*values) -> str:
    """Callers pass the formal publication year first, the item's date next."""
    for value in values:
        found = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", str(value or ""))
        if found:
            return found.group(1)
    return ""


def short_title(title: str, given: str = "") -> str:
    """given is Zotero's Short Title; without one, the title before its subtitle."""
    given = " ".join(str(given or "").split())
    if given:
        return _cut(given, SHORT_TITLE_MAX, "…")
    text = " ".join(str(title or "").split())
    main = _SUBTITLE.split(text, 1)[0].strip()
    return _cut(main or text, SHORT_TITLE_MAX, "…")


def short_name(family: str, year: str, title: str) -> str:
    head = family + year if family and year else ""
    return " ".join(part for part in (head, title) if part)


def short_name_of_file(file_name: str) -> str:
    stem = str(file_name).rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return short_title(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem))  # "Smith et al. 2020" keeps its "et al."


# ── a folder's name on disk ──

FOLDER_NAME_MAX = 48  # UTF-16 units of a paper folder's name, its id, brackets and space included
PATH_MAX = 240  # UTF-16 units of a path made below the data folder (Win32 MAX_PATH 260 with room to spare)


def clean_for_disk(text: str) -> str:
    """The short name itself keeps its punctuation."""
    text = str(text).replace(":", " -").replace("/", "_").replace("\\", "_")
    text = "".join(" " if c in "\r\n\t" else c for c in text if c not in '*?"<>|' and (c in "\r\n\t" or ord(c) >= 0x20))
    return re.sub(r"\s+", " ", text).strip()


def disk_name(paper_id: str, name: str, limit: int = FOLDER_NAME_MAX) -> str:
    """No space or dot at the end (Windows drops them); "[id]" alone when nothing of the name is left."""
    head = f"[{paper_id}]"
    rest = _cut(clean_for_disk(name), limit - utf16_length(head) - 1).rstrip(" .")
    return f"{head} {rest}" if rest else head


def path_fits(root, *parts: str, limit: int = PATH_MAX) -> bool:
    text = "\\".join([str(root).rstrip("\\/"), *parts])
    return utf16_length(text) <= limit


def make_paper_id(surname: str, year: str | int, suffix: str = "") -> str:
    """The caller decides how the surname is spelled."""
    return f"{surname}{year}{suffix}"


def paper_id_of_source(source_sha256: str) -> str:
    """The paper id the desktop gives a processed file: by its content, before an author and year are known."""
    return f"DOC_{source_sha256[:16].upper()}"


def folder_name(paper_id: str, display: str) -> str:
    return f"[{paper_id}] {display}"


def file_name(kind: str, paper_id: str, display: str, ext: str) -> str:
    return f"[{kind}][{paper_id}] {display}.{ext}"
