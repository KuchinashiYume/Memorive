"""README.md, AGENTS.md and DATA_FILES.md in the data root (DATA_FILES.md, "The data folder"): what each folder is and
what may be edited by hand, for people; what to read first, how to look things up and how to write, for agents; and
the file formats, as this version of memo writes them, which the other two link (also with no network).

memo writes them at each start of the research workspace (service.py): README.md in the interface language,
AGENTS.md in English, since only agents read it, DATA_FILES.md as the program carries it (the package has it at its
root, BUILD_RESOURCES.json; a source checkout in memorive_desktop/). Each begins with
MARK; a file of that name without MARK as its first line is the user's own and is never touched (GUIDE_KEPT). A file
that has MARK is written again only when its text is not the one memo would write: a new version, another interface
language, or a hand edit (the files say so). The names come from the folder policy (profile_files). A file that
cannot be written is left as it is and reported; the next start tries again.
"""
from __future__ import annotations

from pathlib import Path
import sys

from memorive.platform.folders.policy import load_folder_management_policy
from memorive.platform.records.lines import write_atomic

DATA_FILES_URL = 'https://github.com/KuchinashiYume/Memorive/blob/main/memorive_desktop/DATA_FILES.md'
DATA_FILES_SHIPPED = (Path(getattr(sys, '_MEIPASS', '')) if getattr(sys, 'frozen', False)
                      else Path(__file__).resolve().parents[4]) / 'DATA_FILES.md'
MARK = '<!-- memorive-guide: written by memo at each start -->'

README = {
    'zh-CN': f"""# Memorive 的资料文件夹

Memorive 的论文、对话、知识和设置都在这个文件夹里。项目、导入的对话和工作记忆是普通文件（一行一条 JSON 的 `.jsonl`，或者 Markdown），用文本编辑器就能看；`workspace/` 里的数据库是这些文件的索引，坏了可以从文件重建。

这份说明由 memo 每次启动时按界面语言重写，旁边写给 Agent 的 `AGENTS.md` 用英文写，在这两份里改了都会被盖掉。想自己写一份，删掉第一行的记号，memo 就不再动它。

## 各文件夹

| 位置 | 是什么 | 能不能手改 |
|---|---|---|
| `projects/[P-…] 项目名/` | 一个研究项目：`project.json`，用到的资料 `materials.jsonl`，对话和回答 `chats/`，确认过的知识 `knowledge/`，只在这个项目用的背景 `memory.jsonl`，工作记忆 `work/` 和由它生成的 `STATE.md` | 只改 `conventions.md` 和 `inbox.md` |
| `library/sessions/[S-…] 标题/` | 导入的 AI 对话，一个对话一个文件夹 | 不改 |
| `library/locations.json` | 别的盘上的存储位置 | 不改，到「设置 → 文档与外部查看」的「存储位置」里改 |
| `global/` | 所有项目共用的背景 | 不改 |
| `ledger/redactions.jsonl` | 让 memo 忘掉过什么：编号、时间、原因，没有原文 | 不改 |
| `core_jobs/<任务>/artifacts/[论文号] 题名/` | 一篇论文处理出来的东西：PDF、转出的文字、片段、卡片、分析、两项核查，`review.jsonl` 是你对它们的意见 | 不改 |
| `index/` | 每条记录在哪个文件，每次启动重新生成 | 可以整个删掉 |
| `workspace/`、`service/`、`core_jobs/` 的其他文件、`core_runtime/`、`inbox/` 等 | 数据库、任务、运行日志、缓存、导入的原件 | 不改 |
| `settings/`、`ui/` | 设置和窗口状态 | 到设置页里改 |

方括号里是给人看的短号，真正的编号写在文件里面。项目在 Memorive 里改名，文件夹名不变。

## 手改的规矩

- 改内容、删东西，到 Memorive 里做。直接改这里的文件，下次启动读不进去，之后还可能被盖掉；删掉一个记录文件，下次启动 memo 会把这条记录也删掉。
- `conventions.md`：你希望 Agent 在这个项目里怎么做，用自己的话写。memo 只在项目有第一件工作时写一次开头，之后不动。
- `inbox.md`：memo 没开时，Agent 把要记的写在横线下面；下一个连上 memo 的 Agent 把它们记下来，横线下面清空。
- 一份文件被别的程序占着或者坏了，memo 不覆盖它，也不当成删除，启动时写进运行日志。

## 备份

退出 Memorive，复制整个文件夹，再加上你添加的每个存储位置。从旧版升级到 v2.00 后第一次启动时，memo 把原来的资料库整份备份到 `workspace/research_workspace/research_workspace_v1.before-files.sqlite3`，再把资料导成这些文件。

文件格式见旁边的 [DATA_FILES.md](DATA_FILES.md)，是这一版 memo 写的格式；新版本的说明在 [GitHub]({DATA_FILES_URL})。
""",
}

# For agents only, so in English whatever the interface language (yume 2026-11-28), like STATE.md.
AGENTS = f"""# For agents: this data folder

This is the data folder of Memorive: the user's papers, conversations, knowledge and the state of their projects. `README.md` says what each folder is and what may be edited by hand. memo writes this file again at each start.

## Read first

1. `projects/[P-…] <name>/STATE.md` of the project you work on: the works being done, put aside and done, the next step of each, and the conventions agents recorded.
2. `conventions.md` in the same folder: the user's conventions. Follow them.
3. Notes below the line of `inbox.md`, if any: what an earlier agent noted while memo was not running.

## Look things up

- When memo is running and you are connected, use its tools: `memo_search` for excerpts, `memo_read_evidence` to read an excerpt again by its id, `memo_work_list` and `memo_work_resume` to go on with a work, `memo_work_search` for work records. Before you merge, push, delete or publish, call `memo_work_search` with `before_action` for the conventions about it. You get only the projects the user granted you, and every excerpt comes with its source.
- You may also read the files directly; read only the project you work on. A `.jsonl` file holds one JSON object per line, and the last line of an `id` is the record as it is now. A record kept as one file starts with a header between `---` lines, one `key: JSON value` per line, then Markdown. The formats are in [DATA_FILES.md](DATA_FILES.md) next to this file, as this version of memo writes them (newer versions: [GitHub]({DATA_FILES_URL})).

## Write

- Record progress, assessments, decisions and conventions with `memo_work_update`. A decision or a convention needs the user's own words as its source; do not write a guess as settled; never write a secret.
- When memo is not running, write what you would record below the line of the project's `inbox.md`; record it with `memo_work_update` the next time memo is running.
- Do not edit or delete any other file: `conventions.md` is the user's, `STATE.md` is made again, memo writes the record files, and deleting a file deletes its record.
"""


def write_guides(root: Path | str, locale: str, formats: Path = DATA_FILES_SHIPPED) -> list[str]:
    """Write README.md, AGENTS.md and DATA_FILES.md into the data root, README.md in this interface language (zh-CN
    while a language has no text yet). formats: the DATA_FILES.md the program carries. Returns what was not written:
    GUIDE_KEPT:<name> for a file of the user's own (no MARK as its first line), GUIDE_NOT_WRITTEN:<name>:<error> for one
    that could not be written (also DATA_FILES.md when the program does not carry it)."""
    names = load_folder_management_policy().payload['profile_files']
    problems = []
    try:
        shipped = Path(formats).read_text(encoding='utf-8-sig')
    except OSError as error:
        shipped = None
        problems.append(f'GUIDE_NOT_WRITTEN:{names["DATA_FORMATS"]}:{type(error).__name__}')
    for logical, texts in (('DATA_README', README), ('DATA_AGENTS', AGENTS), ('DATA_FORMATS', shipped)):
        if texts is None:
            continue
        path = Path(root) / names[logical]
        text = texts if isinstance(texts, str) else texts.get(locale, texts['zh-CN'])
        data = (MARK + '\n' + text).encode('utf-8')
        try:
            if path.exists():
                old = path.read_bytes()
                if old == data:
                    continue
                if old.decode('utf-8-sig', errors='replace').split('\n', 1)[0].rstrip('\r') != MARK:
                    problems.append(f'GUIDE_KEPT:{names[logical]}')
                    continue
            write_atomic(path, data, journal=False)
        except OSError as error:
            problems.append(f'GUIDE_NOT_WRITTEN:{names[logical]}:{type(error).__name__}')
    return problems
