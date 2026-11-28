"""README.md and AGENTS.md in the data root (DATA_FILES.md, "The data folder"): what each folder is and what may be
edited by hand, for people; what to read first, how to look things up and how to write, for agents.

memo writes both at each start of the research workspace (service.py), in the interface language. Each begins with
MARK; a file of that name without MARK as its first line is the user's own and is never touched (GUIDE_KEPT). A file
that has MARK is written again only when its text is not the one memo would write: a new version, another interface
language, or a hand edit (the files say so). The names come from the folder policy (profile_files). A file that
cannot be written is left as it is and reported; the next start tries again.
"""
from __future__ import annotations

from pathlib import Path

from memorive.platform.folders.policy import load_folder_management_policy
from memorive.platform.records.lines import write_atomic

DATA_FILES_URL = 'https://github.com/KuchinashiYume/Memorive/blob/main/memorive_desktop/DATA_FILES.md'
MARK = '<!-- memorive-guide: written by memo at each start -->'

README = {
    'zh-CN': f"""# Memorive 的资料文件夹

Memorive 的论文、对话、知识和设置都在这个文件夹里。项目、导入的对话和工作记忆是普通文件（一行一条 JSON 的 `.jsonl`，或者 Markdown），用文本编辑器就能看；`workspace/` 里的数据库是这些文件的索引，坏了可以从文件重建。

这份说明和旁边的 `AGENTS.md` 由 memo 每次启动时按界面语言重写，在这里改了会被盖掉。想自己写一份，删掉第一行的记号，memo 就不再动它。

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

文件格式见 [DATA_FILES.md]({DATA_FILES_URL})。
""",
}

AGENTS = {
    'zh-CN': f"""# 给 Agent：这个资料文件夹

这是 Memorive 的资料文件夹，用户的论文、对话、知识和项目进展都在这里。各文件夹是什么、哪些能手改，见 `README.md`。这份文件由 memo 每次启动时重写。

## 先读

1. 你在做的项目的 `projects/[P-…] 项目名/STATE.md`：在做、放下和做完的工作，每件的下一步，Agent 记下的约定。
2. 同一个文件夹的 `conventions.md`：用户写的约定，照着做。
3. `inbox.md` 横线下面如果有笔记，是上一个 Agent 在 memo 没开时留的。

## 查

- memo 开着、你已经接入时，用 memo 的工具：`memo_search` 找片段，`memo_read_evidence` 按编号重读原文，`memo_work_list` 和 `memo_work_resume` 接着上次的工作，`memo_work_search` 找工作记录。合并、推送、删除、发布之前，用 `memo_work_search` 带 `before_action` 查约定。这样拿到的只有用户授权给你的项目，片段带出处。
- 也可以直接读文件，只读你在做的那个项目。`.jsonl` 一行一条 JSON，同一个 `id` 以最后一行为准；一条一个文件的记录，开头 `---` 之间每行一个 `键: JSON 值`，下面是 Markdown。格式见 [DATA_FILES.md]({DATA_FILES_URL})。

## 写

- 用 `memo_work_update` 记进度、判断、决定、约定。决定和约定要带用户的原话作出处；猜的不要写成定的；不要写密钥。
- memo 没开时，把要记的写在项目 `inbox.md` 的横线下面，下次连上 memo 时用 `memo_work_update` 记下。
- 别的文件不要改，也不要删：`conventions.md` 是用户的，`STATE.md` 会重新生成，记录文件由 memo 写，删掉一个文件等于删掉那条记录。
""",
}


def write_guides(root: Path | str, locale: str) -> list[str]:
    """Write README.md and AGENTS.md into the data root in this interface language (zh-CN while a language has no
    text yet). Returns what was not written: GUIDE_KEPT:<name> for a file of the user's own (no MARK as its first
    line), GUIDE_NOT_WRITTEN:<name>:<error> for one that could not be written."""
    names = load_folder_management_policy().payload['profile_files']
    problems = []
    for logical, texts in (('DATA_README', README), ('DATA_AGENTS', AGENTS)):
        path = Path(root) / names[logical]
        data = (MARK + '\n' + texts.get(locale, texts['zh-CN'])).encode('utf-8')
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
