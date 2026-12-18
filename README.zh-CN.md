<h1><img src="docs/images/readme/memorive-logo.svg" alt="Memorive" width="320"></h1>

可查证、可接续的本地研究工作台。

[English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

### [⬇ 下载 Memorive Windows 版](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe)

v3.01 · Windows 10 22H2 / Windows 11 · x64 · 约 95 MB · [其他下载](#31-下载) · [使用指南](memorive_desktop/product/desktop/help/zh-CN/manual.md) · [设计文档](memorive_desktop/product/desktop/help/zh-CN/design.md) · [问题反馈](https://github.com/KuchinashiYume/Memorive/issues)

宣传片：[YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/)　使用指南视频：[YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2)

## 升级前请看

**从 v2.01 升级，又在用向量检索的，升级后要另外装向量组件。** 安装包不再带它，下载和装法见 [3.1](#31-下载)。没装时，新处理的论文按文字检索，已经算好的向量和选好的模型都留着。

直接运行新的安装包就能升级，不用先卸载。升级前请退出 Memorive，把整个资料文件夹复制一份。

**v1.03 等旧版不支持读取已经升级到 v2.00 及以后的资料目录**，从它们升级也没有测试过，建议重新安装新版本。继续使用旧版时，请将备份还原到独立的资料目录。

## 摘要

Memorive 是一款本地研究工作台：整理和比较项目里的资料，打开引用核对出处，把确认过的结论留给下一次研究。论文、网页和 AI 对话导入后保留原件，AI 把它们整理成文献卡片和对话精炼，需要时再写分析报告；卡片和分析里的内容标明出自原文的哪一页、哪一段。提问时，回答里的引用能打开原文核对；你确认过的结论存进知识库，下一次检索和提问时与原文一起用到。

**给 Agent 用。** Claude Code、Codex 等 Agent 接上以后，能在你的资料里找到论文，读卡片里的一条，再回到原文核对，答案里的页码点开就是原文那一段；也能替你把论文做成卡片。授权以后，它们还能读写项目里的进展、约定和待定事项，接着上次的工作做（测试版）。

资料和设置存在你的电脑上，项目、对话和知识是资料文件夹里能直接打开的普通文件。模型可以用云端 API、本机已登录的命令行工具或本地模型；选了云端模型，用到的那一步会把相关内容发给那家服务。

![图 1　Memorive 的研究循环](docs/images/readme/zh-CN/research-loop.png)

*图 1　Memorive 的研究循环。资料从四周进入，经过读、理、证、存，确认的知识回到循环里。*

## 1 引言

研究中的积累往往散在各处：PDF 存在文件夹里，读书笔记写在笔记软件里，和 AI 讨论出的想法留在聊天记录里。时间一长，记得某个结论，却找不到它出自哪里，也想不起当时有没有核对过。AI 能很快读完和总结资料，可它的输出一旦和来源断开，就很难放心地用进研究，下一次也接不上。

Memorive 围绕两件事设计：查证和接续。查证，是卡片、分析和回答里的内容与原文位置连在一起，随时能点回去看。接续，是人核对确认过的结论存进知识库，下次检索时和原文一起被找到，下一次研究从这里接着做。AI 负责阅读、整理和回答，人负责判断哪些内容可以留下。它适合在一个课题里反复对照多篇论文、做笔记、问不同 AI 的学生和研究者。

## 2 一份资料经过的流程

一份资料从导入到成为可用的知识，依次经过读、理、证、存四个阶段（图 2）。

![图 2　资料的处理流程](docs/images/readme/zh-CN/research-flow.png)

*图 2　资料的处理流程。已确认的知识回到检索中，供之后的提问使用。*

**读。** 资料从收件箱导入，先看预览，再决定什么时候处理。研究问答里也可以直接添加 PDF、图片、Word、Markdown 或 TXT，加进来就能提问；点「收进资料库」，它就像收件箱里的论文一样做成卡片。Zotero、Obsidian 和文件夹里的论文，可以一次选多篇来处理。本机 Codex、Claude Code 的对话记录和浏览器插件录入的网页对话，在会话管理里统一整理，精炼成要点、决定和待办。

**理。** 每篇资料处理完，得到转换后和清理后的两份 Markdown 全文和一张文献卡片；在设置里打开分析，还有一份分析报告。新安装默认不做分析，从旧版升级的保持原来的设置。只做了卡片的论文，打开 07 后可以在资料库里补分析：对这张卡问一个问题，补出一份分析，单独复核。卡片记录研究对象、方法、关键数值、结果和局限，每一条都能点开原文；旁边可以写你自己的取舍，重做过的旧卡片也留着。分析报告在卡片的基础上给出解读。处理分成九个步骤，哪一步出错就从哪一步重试。没做分析、跳过了核对的，当前任务和资料库里都有标记；文件缺失在当前任务和资料库里标出，交付失败在当前任务里标出。

**证。** 一次对话可以选入多篇文献，比较它们的方法、样本条件、结果和局限。新对话默认检索整个项目，也可以只用这次对话加进来的资料。回答里的每条引用都能点开，显示原文的片段、页码或行号，数字和结论有没有依据，对照一下就清楚（图 3）。

![图 3　点开回答里的引用，直接看到原文出处](docs/images/readme/zh-CN/open-citation.jpg)

*图 3　点开回答里的引用，直接看到原文出处。图中的文章是为演示编写的虚构文章。*

**存。** 研究问答会提出值得保存的结论。检查过它的主张、适用范围和引用之后，确认加入知识库，之后的提问就能带上这些背景（图 4）。确认、拒绝和撤回都可以写一句理由，以后查得到当时为什么这样定。研究记录、会话精炼和日报、周报、月报用来回顾进展。

![图 4　确认过的结论存进知识库，成为下一次回答的依据](docs/images/readme/zh-CN/knowledge.jpg)

*图 4　确认过的结论存进知识库，成为下一次回答的依据。图中的文章是为演示编写的虚构文章。*

原文、各个版本和生成的结果分开保存；检索用来找内容，核对时以原文为准。各部分的设计和实现见[设计文档](memorive_desktop/product/desktop/help/zh-CN/design.md)。

## 3 快速开始

![图 5　Memorive 的研究问答](docs/images/readme/zh-CN/chat.jpg)

*图 5　Memorive 的研究问答：左边是项目和对话，右边是带引用的回答。图中的文章是为演示编写的虚构文章。*

### 3.1 下载

第一次使用，下载安装包就够了，其他文件按需选择。

| 用途 | 下载 |
| --- | --- |
| 安装 Memorive（推荐） | [Memorive-Setup-3.01-x64.exe](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Setup-3.01-x64.exe) |
| 免安装使用 | [完整便携包](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Portable-3.01-x64.zip)，解压整个文件夹后运行 |
| 向量组件（可选） | [Memorive-3.01-vectors.zip](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-vectors.zip)，约 36 MB。用向量检索才要装：解压到 `Memorive.exe` 所在的文件夹，让 `Memorive-vectors` 文件夹和 `Memorive.exe` 并排，重启生效。要和 Memorive 同一个版本 |
| 使用文档 | [简体中文、英文、日文的 PDF、Markdown 与网页版](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Documentation.zip) |
| 宣传片 | [YouTube](https://www.youtube.com/watch?v=4xAiyLU-H48) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/) · [HTML](https://github.com/KuchinashiYume/Memorive/releases/download/v2.00/Memorive-2.00-Promo.html)（单个文件，用浏览器打开即可播放） |
| 使用指南视频 | [YouTube](https://www.youtube.com/watch?v=k6wvgojGXss) · [bilibili](https://www.bilibili.com/video/BV1oEkpz2E1x/?p=2) |
| 作者附带的表情包（可选） | [下载](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-Expression-Pack.zip)，解压后在“设置 → 外观与辅助功能 → 表情包 → 从文件夹安装表情包”里选 `memorive-classic` 文件夹。素材不适用 MIT 许可，见包内的 `ASSET_NOTICE.md`。程序自带的颜文字表情 Ciallo～(∠・ω< )⌒☆ 不用下载 |
| 浏览器插件 | 随 Memorive 安装，在“设置 → 对话精炼设置 → 网页录入”里连接浏览器 |
| Obsidian / Zotero 插件（2.1.0） | 随 Memorive 安装，在“设置 → 研究问答 → 资料来源”里装。也可以单独下载：[Obsidian 插件](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Obsidian-Companion-2.1.0.zip) · [Zotero 插件](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Zotero-Companion-2.1.0.xpi) · [安装说明](memorive_desktop/integrations/README.md) |
| 研究 Skill（单独使用） | [memo-research Skill](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-Research-Skill-3.01.zip) |
| 老字体论文（可选） | Memorive-PDF，在 [v3.01 发布页](https://github.com/KuchinashiYume/Memorive/releases/tag/v3.01)下载。少数用旧字体排的论文和个别损坏的 PDF 要它才能读全，平常的论文用不到。按 AGPL-3.0 授权 |
| 源码 | [v3.01 桌面源码](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/Memorive-3.01-desktop-source.zip)（含研究 Skill） · [第三方依赖源码](https://github.com/KuchinashiYume/Memorive/releases/download/v1.02/Memorive-1.02-third-party-sources.zip)（约 592 MB） |
| 校验文件 | [SHA256SUMS.txt](https://github.com/KuchinashiYume/Memorive/releases/download/v3.01/SHA256SUMS.txt) |

旧版本在 [Releases 页面](https://github.com/KuchinashiYume/Memorive/releases)。GitHub 自动附带的 Source code 压缩包只有源码，安装请用上表的安装包。

### 3.2 安装

1. 系统需要 Windows 10 22H2 及以上，或 Windows 11（x64）。
2. 运行安装包。安装包没有 Windows 代码签名，可能弹出安全提示。要确认文件完好，在 PowerShell 里运行 `Get-FileHash -Algorithm SHA256 .\Memorive-Setup-3.01-x64.exe`，和 `SHA256SUMS.txt` 里的值对比。
3. 安装向导的“系统检查”会列出缺少的组件（.NET Framework 4.8、WebView2 Runtime、Visual C++ v14 x64），按提示装好。Python 已经内置。
4. 选一个文件夹，程序和资料都放在里面，也可以分开放。第一次启动后，到“设置 → 文档与外部查看”确认资料的存放位置。

### 3.3 连接模型

配好下面任意一种就能开始：

- **API**：在“设置 → 模型服务与 API”点「添加」，填服务商和 Key。官方接口不用填地址；中转站和自己的服务，选接口格式、填地址。存好以后读取模型列表选模型，验证通过后分配用途。
- **命令行工具**：先在终端里安装并登录 Codex、Claude Code 等工具，再到“设置 → CLI 接入”选中并验证。
- **本地模型**：启动 Ollama 等本地服务，在“设置 → 本地模型”自动检测或填写地址，读取模型列表。

不同步骤可以用不同的模型，比如读图的步骤要选支持图像的模型。API 额度或命令行工具的订阅需要自己准备。

### 3.4 第一次使用

1. 在“当前流程模型映射”里选好生成和核对用的模型。向量化默认关闭，照样能处理论文、检索原文；要打开，先装向量组件（3.1）。分析默认也关闭，处理只做卡片；要分析报告，点 07 打开它并选模型。
2. 把一篇熟悉的论文拖进收件箱，在“当前任务”里看处理进度。
3. 在资料库里点开这一篇，对照原文看文献卡片是否准确，做了分析的再看分析报告。只有卡片的，打开 07 后在“补分析”里写一个问题，就补出一份分析。
4. 新建研究对话，添加文献，提一个具体的问题，例如“比较这两篇文献的方法、样本条件和主要局限，分别注明出处”。
5. 点开引用核对原文，确认无误后把结论加入知识库。

完整的图文教程在“设置 → 关于与版本 → 使用文档”，也可以读[安装与首次配置](memorive_desktop/INSTALL.md)、[使用指南](memorive_desktop/product/desktop/help/zh-CN/manual.md)，或者看使用指南视频。

## 4 模型、数据与扩展

**模型。** Memorive 支持官方 API、OpenAI 兼容接口、中转服务、本机已登录的命令行工具，以及 Ollama 等本地服务。向量化、卡片生成、分析、审核和定期报告可以各用一个模型。

**数据与费用。** 资料和设置保存在本地。使用云端模型、网页读取或外部检索时，相关内容会发给你选择的服务；敏感资料可以改用本地模型。API Key 存在 Windows 凭据管理器里，设置文件里没有；分享截图、日志或导出记录前先检查一遍。Memorive 不显示费用，花了多少看服务商的账单。

**扩展。**

- **浏览器插件**：在 ChatGPT、Claude、Gemini、DeepSeek、Kimi 等 AI 网站上录制正在看的对话，录入 Memorive 的会话管理。支持 Edge、Chrome 和 Brave。
- **Obsidian 与 Zotero 插件**：把笔记和文献条目接进来，可以检索、提问，选中回答里的一句核对数值，并把结果写回笔记。
- **memo-research Skill**：让 Codex、Claude Code 等 Agent 替你读论文，结果可以带回研究问答，Skill 也能单独使用。
- **让 Agent 用你的资料**：在“设置 → Agent 接入”里打开开关，Codex、Claude Code、Claude Desktop 等 Agent 的命令行版和桌面版都能接。它们能查论文、读卡片和原文、核对一句话里的数字，也能把自己做的卡片交回来，等你采用。新接入的默认能读全部项目、导入文献、用你配好的模型做卡片，会产生模型调用；只想让它读，在高级配置里把权限改成「只读」。你在 Zotero 里写的高亮、评论和笔记默认不给。开关随时能关。
- **表情包**：界面和桌宠的表情来自表情包。程序自带一套颜文字表情 Ciallo；作者另附一套，可以按需下载（3.1）；也可以按说明自己做。

## 5 局限

Memorive 最大的不足是实际测试还远远不够。功能多，每个人的资料和用法也不一样，作者一个人能覆盖的情况很有限。遇到问题或有建议，欢迎发邮件到 [kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com)，或者提交到 [GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues)。

另外几点：Memorive 目前只有 Windows 版；OCR 结果、模型回答和引用都可能出错，请用引用回查对照原文判断；浏览器插件只录入页面上显示过的内容，长对话要边录边滚动；安装包没有代码签名。

## 6 相关工作与致谢

文献结构化解析参考了 Datalab 的 [Marker](https://github.com/datalab-to/marker)，特别是文档分块和保留表格、版面结构的思路，感谢作者和贡献者。Memorive 也可以选用 Marker 做本地解析，运行环境和模型权重需要另行配置，并遵循各自的许可。用到、参考和借鉴的全部项目和网址，列在帮助网页的「关于 → 致谢」。

## 7 开发与修改

Memorive 的架构设计是作者和 Claude 讨论出来的，发展方向是作者和 GPT 讨论出来的。项目自身的代码全部由 OpenAI Codex 和 Anthropic Claude Code 编写和迭代（模型是 OpenAI ChatGPT 5.5–6.2 Sol、Anthropic Claude Opus 4.8–5.5），作者负责需求、产品设计和测试验收。

代码可以自由修改。修改前先读[开发说明](memorive_desktop/DEVELOPING.md)（英文），里面有各部分代码的位置、一个能直接运行的示例，以及改动后要跑的测试。仓库附带的测试控制台在临时数据空间里启动你构建的 Memorive，用来复现问题、检查功能；测试结束后清除临时数据，正式数据保持原样。需要调用真实模型的测试会先征求同意，可能产生费用。见[控制台使用说明](memorive_console/README.md)，从源码构建见[构建说明](memorive_desktop/BUILDING.md)。

## 许可

项目代码从 v2.00 起采用 [MIT 许可证](LICENSE)，v1.x 各版本仍是 AGPL-3.0-only，适用范围见[许可说明](memorive_desktop/LICENSING.md)。这一版测试控制台的代码仍采用 AGPL-3.0-only。可选的 Memorive-PDF 按 AGPL-3.0。作者附带的表情包素材不适用 MIT 许可，见包内的 `ASSET_NOTICE.md`。

界面和桌宠的表情以颜文字显示，表情包的说明见[素材声明](memorive_desktop/ASSET_NOTICE.md)，第三方组件见[第三方说明](memorive_desktop/THIRD_PARTY_NOTICES.md)。

## 反馈

使用问题、错误报告和功能建议请提交到 [GitHub Issues](https://github.com/KuchinashiYume/Memorive/issues)，写明 Memorive 版本和复现步骤，并去掉截图与日志里的 API Key 和私人内容。私密反馈、安全问题或素材权利问题，请发邮件到 [kuchinashiyume01@Gmail.com](mailto:kuchinashiyume01@Gmail.com)。

## 版本历史

- **v3.01**：去掉 v3.00 在收件箱里多出的「已处理」列表，交出去的论文照原来在「当前任务」看，完成后进「历史任务」。直接装在 v3.00 上，资料照用。
- **v3.00**：Agent 能读卡片的每一条、点开原文、核对一句话、做卡片和交回卡片；设置里一个开关接上 Agent，桌面版也能接；资料库先看卡片，能写取舍、换回旧卡片；一次处理多篇；新装默认只做卡片；向量组件改成单独下载，安装包小了四成；拿掉首页、排行榜、研究机会和费用显示。
- **[v2.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.01)**：修好 v2.00 的两个已知问题；英文、日文界面不再夹中文；改进文献分析；设置里加了把研究项目接到自己文件夹的入口。直接用 v2.00 的资料目录。
- **[v2.00](https://github.com/KuchinashiYume/Memorive/releases/tag/v2.00)**：资料成了资料文件夹里的普通文件；Obsidian 和 Zotero 插件、会话精炼重做；浏览器插件改成录制；表情包；资料可以放到别的盘；Agent 能接着做上次的事（测试版）；模型排行榜改用 Epoch AI 和 LMArena；改用 MIT 许可。升级前请先备份资料和设置。
- **[v1.03](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.03)**：新增 memo-research Skill，Agent 读过的论文可以直接加进研究问答，也可以把当前问题交给 Agent；测试控制台支持简体中文、英文、日文，新增审核与结果页面和分享摘要。
- **[v1.02.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02.01)**：设置保存与版本识别修复。
- **[v1.02](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.02)**：文献发现、AI 近况、自定义 CLI、多语言输出、问答归档和签名更新。
- **[v1.01](https://github.com/KuchinashiYume/Memorive/releases/tag/v1.01)**：第一个公开版本，提供文献处理、研究问答和模型连接。
