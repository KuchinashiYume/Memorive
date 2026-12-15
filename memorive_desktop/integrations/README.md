# Memorive 配套插件

[English](README.en.md) · [日本語](README.ja.md)

在 Obsidian 和 Zotero 里直接使用你的 Memorive 研究项目：把笔记、文献和批注加入项目，检索原文并跳回原处，就一篇或整个项目提问，把回答和处理结果写回笔记。插件只和本机的 Memorive 通信，不保存模型密钥；检索和核对数值在本机完成，提问用 Memorive 里设好的问答模型，可能产生费用。

这一版是 2.1.0，适用于 Windows、Obsidian 1.5 及以上、Zotero 10.0，和 Memorive 3.00 一起用。

## 安装

1. 打开 Memorive，在「设置 → 研究问答 → 资料来源」里点 Obsidian 或 Zotero 连接。电脑上已有的 Obsidian 仓库和 Zotero 资料目录会自动列出来，选一个保存即可。
2. **Obsidian**：保存连接后点「安装到仓库」，再到 Obsidian 的「设置 → 第三方插件」里启用 Memorive Companion。
3. **Zotero**：点「显示安装文件」，在 Zotero 的「工具 → 插件」里点右上角的齿轮，选「从文件安装插件」，用这个文件。

插件会自己找到 Memorive 和对应的连接。便携版 Memorive 请在插件设置里填一次 `Memorive.exe` 的路径。

## 使用

**面板**：Obsidian 点左侧的书本图标，Zotero 在右侧栏的 Memo 一栏，看 PDF 时也在。

- **加入项目**：当前这份直接在面板里加入；Zotero 选中多条或整个文献集、Obsidian 的大文件夹，会送到 Memorive 里一次看过再确认。文件损坏、没下载的会单独标出原因，不影响其他的。
- **检索**：输入后按 Enter。每一段标明是论文原文、自己的笔记还是批注，点标题跳到那一页、那条批注或那份笔记。
- **提问**：按 Ctrl+Enter。可以只问当前这篇，也可以问整个项目；回答里的引用都能点开原处。长任务用「交给 Agent」。提问需要 Memorive 开着。
- **核对数值**：选中回答里的一句，点「核对数值」，看每个数字在原文哪张表、哪一行、哪一列、第几页，和这一句对不对得上，点开看原文。
- **提交知识草稿**：选中一句，点「提交为知识草稿」，只带上这一句引的来源；认不出来源时自己勾。草稿在 Memorive 的「知识」里审核，能「回到原答」。
- **选中文字**：在 Obsidian 编辑器右键，或在 Zotero 阅读器选中文字后的小窗里，直接检索或提问。
- **卡片和分析**：论文处理完以后在面板里看，也能写进结果笔记。
- **写回**：回答存成笔记，结果写进 Memorive 管理的那一份。你自己写的内容保留；Memorive 那部分被你改过时不会覆盖，会另存一份。

**记忆文件夹**：Obsidian 面板顶上的「记忆文件夹」（或命令面板里的「打开这个项目的记忆文件夹」）打开这个项目在 Memorive 里的文件夹：确认过的知识（`knowledge/`）、背景记忆（`memory.jsonl`）、研究问答的对话和回答（`chats/`）、项目工作记忆（`work/`）。想在 Obsidian 里看这些：

在 Obsidian 的「打开其他仓库 → 打开本地仓库」里选这个文件夹，把它当成一个单独的仓库打开。知识是带属性的 Markdown，可以直接用 Bases 列出来。这些文件是 Memorive 自己的记录，不能再加入项目当资料。

- 这些文件由 Memorive 写，Memorive 以文件为准。可以看、可以搜；要改知识的状态或忘掉一条记忆，请在 Memorive 里做，手改的内容可能在下一次写入时被盖掉。`conventions.md` 是你自己的，可以直接改。
- 不要在 Obsidian 里删掉、挪走或改名这些文件（挪进子文件夹也算）：Memorive 下次启动会当成这条记录已经删了。
- 在 Memorive 里忘掉的内容，Memorive 清不到 Obsidian 那边：单独打开时 Obsidian 建的 `.obsidian/workspace.json` 记着最近打开的文件（路径里有对话的标题），开着同步或放进 git 的仓库也会留着副本。不想留的，请自己在那边删掉；这个文件夹最好不开同步、不进 git。

已加入的笔记、附件和批注有改动时会自动重新读取，改名、移动也会跟上。不想要的可以从项目移出，原文件不动。

接在 Memorive 上的 Agent 默认读不到你在 Zotero 里写的高亮、评论和子笔记，要给它读，到 Memorive 的「设置 → Agent 接入」里打开「Zotero 私注」。

Zotero 的附件放在别处（链接的附件）时，在连接里添加那个文件夹。群组文献库可以用。插件写的笔记带 `Memorive` 标签，不会再被当成资料读进来；在 Obsidian 里加入整个文件夹时，会跳过存放回答的文件夹。回答里的外部图片不会显示，只留链接。

## 隐私

插件设置里只有连接编号和程序路径，保存在各软件自己的配置中。插件不联网；模型收到什么由 Memorive 的设置决定。

许可证和 AI 开发说明见 [NOTICE.md](NOTICE.md)。

## 从源码打包

`python memorive_desktop/tools/package_companions.py --output <新的输出目录>` 生成 Obsidian ZIP、Zotero XPI 和校验清单。`shared` 里是两个插件共用的面板和文字；改了它们或 Obsidian 的 `plugin.source.js` 后，用 `--build` 重新生成 Obsidian 读取的 `main.js`。
