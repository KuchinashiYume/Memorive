"""How a paper's files and folders are named, from its title and paper id.

Pure string functions, used by document processing (convert, clean, chunk), card distillation,
the library, the folder policy and research recommendations: sanitize_title, truncate_title,
display_title, make_paper_id, folder_name, file_name. The paper id registry, which decides ids
that collide, is memorive/documents/processing/registration.py.

A paper's id stays DOC_<16 hex of its sha256> (paper_id_of_source): unique, and the same whichever way the PDF
came in. What people read is its short name (short_name): the first author's family name and the year, then a
short title, like "Zhang2024 Sleep and memory" or "张2024 睡眠与记忆"; the user can change it. disk_name is the
name a paper's folder will get from it ([id] short name, cleaned for Windows, within a length budget); folders
keep their present names until the library finds a paper's files through its manifest, not by its folder name.
"""
from __future__ import annotations

import re

# Of the nine characters Windows forbids: ':' becomes ' -', '/' becomes '_', the rest (\ * ? " < > |) are removed.
_ILLEGAL_REMOVE = set('\\*?"<>|')
TITLE_MAX = 60


def sanitize_title(title: str) -> str:
    """Replace the colon with ' -' and the slash with '_', remove the other forbidden characters, collapse spaces."""
    title = title.replace(":", " -").replace("/", "_")
    title = "".join(c for c in title if c not in _ILLEGAL_REMOVE)
    return re.sub(r"\s+", " ", title).strip()


def truncate_title(title: str, limit: int = TITLE_MAX) -> str:
    """Cut a long title at a word boundary near limit characters and add '…' (the card keeps the full title)."""
    if len(title) <= limit:
        return title
    cut = title[:limit].rsplit(" ", 1)[0].rstrip()
    return (cut or title[:limit].rstrip()) + "…"


def display_title(title: str) -> str:
    """The title used in folder and file names: sanitized, then truncated."""
    return truncate_title(sanitize_title(title))


# ── short names ──

SHORT_TITLE_MAX = 60  # UTF-16 units of the short title in a short name
_SUBTITLE = re.compile(r"\s*(?::|：|\s—\s|—|\s-\s|\s–\s)\s*")
_CJK = re.compile(r"[\u3000-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def utf16_length(text: str) -> int:
    """Length as Windows counts it in a path: UTF-16 code units (an emoji is two)."""
    return len(text.encode("utf-16-le")) // 2


def _cut(text: str, limit: int, mark: str = "") -> str:
    """text within limit UTF-16 units, whole characters, at a word boundary when one is near (not in CJK text)."""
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
    """The first author's family name as Zotero holds it: lastName as it is (a compound name, Chinese, accents),
    or the single-field name of an institution. Creators: Zotero's {creatorType, lastName, firstName, name}; an
    author before an editor. "" when none is structured (an older companion sent only display strings)."""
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
    """The first four-digit year among values, in order: the formal publication year first, the item's date next."""
    for value in values:
        found = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", str(value or ""))
        if found:
            return found.group(1)
    return ""


def short_title(title: str, given: str = "") -> str:
    """A short title: the one given (Zotero's Short Title), else the title before its subtitle; whitespace
    collapsed, at most SHORT_TITLE_MAX UTF-16 units."""
    given = " ".join(str(given or "").split())
    if given:
        return _cut(given, SHORT_TITLE_MAX, "…")
    text = " ".join(str(title or "").split())
    main = _SUBTITLE.split(text, 1)[0].strip()
    return _cut(main or text, SHORT_TITLE_MAX, "…")


def short_name(family: str, year: str, title: str) -> str:
    """"Zhang2024 Sleep and memory": family name and year together, a space, the short title. Without a family name
    or a year it is the short title alone; without a title, the family name and year."""
    head = family + year if family and year else ""
    return " ".join(part for part in (head, title) if part)


def short_name_of_file(file_name: str) -> str:
    """The short name of a paper that came without a bibliography: a short title from its file name."""
    stem = str(file_name).rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return short_title(re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem))  # "Smith et al. 2020" keeps its "et al."


# ── a folder's name on disk ──

FOLDER_NAME_MAX = 48  # UTF-16 units of a paper folder's name, its id, brackets and space included
PATH_MAX = 240  # UTF-16 units of a path made below the data folder (Win32 MAX_PATH 260 with room to spare)


def clean_for_disk(text: str) -> str:
    """A name Windows accepts: ':' as ' -', '/' and '\\' as '_', * ? " < > | removed, line breaks and tabs as spaces,
    other control characters removed, whitespace collapsed. The short name itself keeps its punctuation."""
    text = str(text).replace(":", " -").replace("/", "_").replace("\\", "_")
    text = "".join(" " if c in "\r\n\t" else c for c in text if c not in '*?"<>|' and (c in "\r\n\t" or ord(c) >= 0x20))
    return re.sub(r"\s+", " ", text).strip()


def disk_name(paper_id: str, name: str, limit: int = FOLDER_NAME_MAX) -> str:
    """The folder name "[id] short name" within limit UTF-16 units: the cleaned name cut to fit, no space or dot at the
    end (Windows drops them); "[id]" alone when nothing of the name is left."""
    head = f"[{paper_id}]"
    rest = _cut(clean_for_disk(name), limit - utf16_length(head) - 1).rstrip(" .")
    return f"{head} {rest}" if rest else head


def path_fits(root, *parts: str, limit: int = PATH_MAX) -> bool:
    """Whether a path made of root and parts stays within limit UTF-16 units (separators counted)."""
    text = "\\".join([str(root).rstrip("\\/"), *parts])
    return utf16_length(text) <= limit


def make_paper_id(surname: str, year: str | int, suffix: str = "") -> str:
    """paper_id = surname + year (+ a suffix after a collision), without brackets. The caller decides the surname's spelling."""
    return f"{surname}{year}{suffix}"


def paper_id_of_source(source_sha256: str) -> str:
    """The paper id the desktop gives a processed file: by its content, before an author and year are known."""
    return f"DOC_{source_sha256[:16].upper()}"


def folder_name(paper_id: str, display: str) -> str:
    """Folder name: [paper_id] title (display is already sanitized and truncated)."""
    return f"[{paper_id}] {display}"


def file_name(kind: str, paper_id: str, display: str, ext: str) -> str:
    """File name: [kind][paper_id] title.ext."""
    return f"[{kind}][{paper_id}] {display}.{ext}"
