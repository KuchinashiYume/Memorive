"""Reconcile an explicit claim about a named table's supplied excerpts with the sent request."""
import re
import unicodedata

from memorive.research.workspace.context_selection import confirmed_table_excerpt_ids, requested_table_labels, table_labels

_SMALL = "zero one two three four five six seven eight nine ten".split()
_CJK = dict(zip("零一二三四五六七八九", range(10)), 两=2, 兩=2)
_COUNT = r"(?P<n>[0-9０-９]+|[零一二两兩三四五六七八九十]+)"
_EN_COUNT = r"(?P<n>\d+|" + "|".join(_SMALL) + r")"
# Match a reader's statement of what it received, never the number of rows,
# cited excerpts, study participants or quantities in the source.
_REPORTS = (
    (re.compile(r"(?:本次|此次|这次|這次|我)(?:我)?(?:只|仅|僅)(?:拿到|收到|获得|獲得|看到了?)"
                r"(?:了)?(?:该表|該表|这张表|這張表|表格)(?:的)?\s*" + _COUNT + r"\s*(?:段|个|個)(?:摘录|摘錄|片段|节选|節選)(?=[，。；,.;\n]|$)"),
     "本次收到的材料中，至少有 {} 段摘录包含所问表格"),
    (re.compile(r"(?:(?:这[个张]|這[個張]|该|該)?表格?(?:被)?|(?:摘录|摘錄)把(?:该|該|这张|這張)?表格?)"
                r"(?:拆|分)(?:成|为|為|在)(?:了)?\s*" + _COUNT +
                r"\s*段(?:(?:摘录|摘錄|片段)(?:[里裡中])?|[里裡中])(?=[，。；,.;\n]|$)"),
     "本次收到的材料中，至少有 {} 段摘录包含所问表格"),
    (re.compile(r"I (?:only (?:received|saw|had access to)|was (?:only )?(?:given|shown)(?: only)?)\s+"
                + _EN_COUNT + r"\s+(?:table excerpts?|excerpts? (?:of|from) (?:the|this) table)(?=\s*[,.;:!?]|$)", re.I),
     "The supplied excerpt count for the requested table is at least {}"),
    (re.compile(r"(?:今回(?:受け取った|提示された)|私に(?:届いた|提示された))(?:表の)?(?:抜粋|断片)(?:は|が)\s*"
                + _COUNT + r"\s*(?:つ|件|個)(?:だけ|のみ)(?:でした|です|だった|である|だ)?(?=[。、，,.;\n]|$)"),
     "今回提示された資料には、該当する表の抜粋が少なくとも{}件含まれます"),
)


def _number(token):
    token = unicodedata.normalize("NFKC", token).lower()
    if token.isdecimal():
        return int(token) if len(token) <= 8 else None
    if token in _SMALL:
        return _SMALL.index(token)
    if token in _CJK:
        return _CJK[token]
    tens, sep, units = token.partition("十")
    if sep and (not tens or tens in _CJK) and (not units or units in _CJK):
        return _CJK.get(tens, 1) * 10 + _CJK.get(units, 0)
    return None


def reconcile_table_excerpt_count(text, question, evidence):
    """Use a proven lower bound. Keep quotes, source values and unknown scopes intact."""
    found = []
    result = []
    ids = None
    requested = requested_table_labels(question)
    scope = requested
    fence = ""
    for line in text.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ""
        elif not fence and not line.lstrip().startswith(">"):
            scope = table_labels(line) or scope
            list_marker = re.match(r' {0,3}(?:\d{1,9}[.)、]|[-+*])[ \t]+', line)
            start = list_marker.end() if list_marker else 0
            for pattern, corrected in _REPORTS:
                match = pattern.match(line, start)
                if not match or scope != requested:
                    continue
                if ids is None:
                    ids = confirmed_table_excerpt_ids(evidence, question)
                reported = _number(match["n"])
                if reported is not None and reported < len(ids):
                    found.append({"reported": reported, "minimum_supplied": len(ids), "excerpt_ids": ids})
                    line = line[:start] + corrected.format(len(ids)) + line[match.end():]
                break
        result.append(line)
    return "".join(result), found
