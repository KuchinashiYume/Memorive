# Memorive 设计文档

v3.00 · 2026 年 12 月

写给要读懂、改动或评审这套代码的人。怎么用，看使用指南；改哪个文件、跑哪些测试，看随源码的 [DEVELOPING.md](https://github.com/KuchinashiYume/Memorive/blob/main/memorive_desktop/DEVELOPING.md)。路径从 `memorive_desktop/` 算起，`memorive/` 指 `source/memorive/`。

## 1 目标和约束

| 目标 | 落在哪里 |
|---|---|
| 追溯 | 卡片字段 → `chunk_id` → 页；回答 → `evidence_id` 加内容哈希；卡片条目 → `card_version_id` 加 `entry_id`，换了新卡还能打开旧的那一版。链上任何一环的哈希对不上，读取就失败，不降级显示 |
| 成长 | 人确认过的结论作为派生资料进同一个索引，带父片段；父片段失效，它跟着失效 |
| 给 Agent 用 | MCP stdio 接入，按接入授权；查资料、读卡片条目、制卡、交草稿、项目工作记忆（[第 11 章](#11-给-agent-用)）。2026 年 11 月定为主方向 |

到处都守的约束：

1. **状态在本机。** 出站只发生在[第 13 章](#13-边界)说的那些步骤（表在[使用指南 11.3](manual.md#113-隐私什么会发给谁)），每一步由用户选的模型决定去向。
2. **原件只读，产物只增。** 处理不覆盖前一步，重做产生新任务。
3. **引用闭包。** 回答的 `citations` 由 JSON schema 的 `enum` 绑在这次给出的片段编号上，越界整份不收。
4. **数字闭包。** 卡片里的关键数字带原文引文，数字要在引文里；没有资料时，回答里含数字的句子整句去掉。
5. **人工准入。** 知识、精炼、卡片终审都停在待确认。Agent 的工作记录例外：即写即用，只算“某个 Agent 说的”。
6. **改动留版本和作者。** 回答、精炼、知识、工作记录都一样。
7. **先落盘，再出站。** 模型调用前写 `pre` 记录并 fsync，回来写 `post`；记录里没有正文、请求头和密钥。

代价：多占磁盘，多一步确认，宁可答“没找到”。

## 2 全貌

### 2.1 一圈

![图 1](figures/d-loop.jpg)

*图 1　一圈：资料从四周进来，经过读、理、证、存，人确认过的结论回到圈里。虚线空圈是留给以后的。*

每一步的产物是一个文件或一行记录，写着来源和 SHA-256；后一步只认指纹对得上的前一步。

| 步 | 产物 | 存在哪 |
|---|---|---|
| 读 | 原件副本；连接里的笔记登记 | `inbox/`，研究库 `connector_document` |
| 理 | RawMD、CleanMD、段、向量、卡片、分析；卡片的版本和条目 | 任务的产物文件夹，Chroma，`chunk_vectors.sqlite3`；`library/card_versions/` |
| 证 | 片段、回答、引用 | `research_workspace_v1.sqlite3` |
| 存 | 知识笔记（派生资料） | 同上，另有一份 Markdown |

### 2.2 进程和通道

`Memorive.exe` 是一个文件，选项决定跑哪一部分（`product/desktop/app.py`）：

| 进程 | 选项 | 职责 | 生命周期 |
|---|---|---|---|
| 窗口 | 无 | WebView2 页面，`ProductApi`，研究问答，资料库 | 每份资料一个；再次启动把要打开的东西写进激活队列后退出 |
| 后台服务 | `--desktop-service-mode` | 设置、模型调用、论文处理、定时任务、存储搬移 | 窗口带起；可以在窗口关掉后继续 |
| Agent、插件 | `--memo-agent` | MCP stdio，或插件的逐行 JSON | 由对方启动和结束 |
| Skill | `--memo-bridge`、`--memo-sources` | 给没有 Python 的电脑跑 Skill 脚本 | 一次一条命令 |
| PDF 转换 | 内部 | 隔离的 PDFium 转换，崩溃不带走服务 | 一篇一次 |
| 引用链接 | 启动器带 `--memo-evidence-links` | 在 `127.0.0.1` 上等 Agent 回答里的页码链接，窗口关着就先打开窗口 | 打包版的 Agent 接入带起，窗口退出后仍在 |
| 更新、自检 | 内部 | 离线维护，不构造 `ProductApi` | 一次 |

**窗口和服务之间**是回环连接（`desktop/service/`）：服务把端口写进端点文件，口令由窗口从环境变量给，不落盘；连上先过一次性 HMAC-SHA256 挑战（32 字节随机数，30 秒有效，用过作废，对端必须是回环地址）。帧是带长度的规范 JSON，上限 1 MiB，拒绝 NaN 和多余字段。断线后只有名单里的只读方法自动重连重发，写操作绝不发第二次。发模型请求的 6 个方法不设超时。

**页面和 Python 之间**只有 `window.pywebview.api.call(方法, 参数)`。每个方法要在 `desktop/api/common.py` 的名单里，由 `ProductApi` 转给管它的区。

论文处理放服务里，因为耗时长、占模型；研究问答放窗口里，因为它随时读写对话。两边的模型请求都从服务的同一个出口发（[第 7 章](#7-模型怎么调用)），排队、调用记录、密钥只有一处。

### 2.3 七个区

| 区 | 管什么 | 独占写的数据 |
|---|---|---|
| `desktop` | 窗口、服务、设置、当前任务、消息、工作日志 | 设置、窗口状态、消息 |
| `documents` | 收件箱、处理流程、卡片、核对、资料库、存储位置 | 论文产物、任务文件夹、存储登记簿 |
| `research` | 研究问答、检索、给 Agent 的接口、文献发现、报告、AI 近况 | 研究库、研究向量、运行文件夹 |
| `sessions` | 对话的导入、录制、精炼 | 会话档案 |
| `models` | 每一次模型调用：三条路、命令行、调用记录、排队 | 调用记录、模型快照 |
| `exams` | 模型考试 | 考试计划、结果、成绩 |
| `platform` | 文件夹、任务、锁、日志、语言、密钥、PDF | 任务库、日志 |

![图 2](figures/d-areas.jpg)

*图 2　七个区和调用的方向：窗口一侧调用业务，业务调用模型，谁都可以用底座。*

按“谁的数据”分：一份数据只有一个区能写，别的区问它要，不开它的文件。换存法、搬盘时只改一处。`platform` 不引用任何业务区。仍有几处从下往上引用的，逐条列在 `DEVELOPING.md`「How a feature runs」，改到时顺手理。

**代码和测试。** `memorive/desktop/api/`、`memorive/desktop/service/`；`tests/run_tests.py` 把所有数据文件夹指到临时目录再跑，直接跑 `pytest` 会被 `tests/conftest.py` 拦下。

## 3 一篇论文怎么处理

### 3.1 节点

![图 3](figures/d-paper.jpg)

*图 3　一篇论文的节点。青色写，紫色核对，最好是两家模型；逻辑分析读 01 的文字，按篇勾选，结果一起交给人。*

| 节点 | 输入 → 产物 | 模型 |
|---|---|---|
| `01_DOCUMENT_INGEST` | 原件 → RawMD → CleanMD → Chunks | 需要读图的页才用 |
| `E2_DATA_REVIEW` | RawMD → 数值核查报告 | 无 |
| `02_CHUNK_EMBEDDING` | Chunks → 向量 | 向量模型（可选，默认关闭；要有向量组件，见 [9.5](#95-安装卸载再装)） |
| `03_CARD_DISTILL` | Chunks → 卡片 | 对话模型 |
| `04_CARD_CROSS_CHECK` | 卡片 + 段 → 逐项核对 | 对话模型，最好另一家 |
| `05_CARD_ADMISSION` | 核对 → 卡片状态、每项可信程度 | 无 |
| `06_CONTEXT_PACK` | 原文段、卡片、可选向量 → 材料包 | 原文或沿用 02 |
| `07_ANALYSIS` | 材料包 → 分析 | 对话模型 |
| `08_JUDGMENT_CROSS_CHECK` | 结论 + 所引的段 → 反驳意见 | 对话模型 |
| `09_HUMAN_FINAL` | 人看过卡片（和分析）→ 确认记录 | 无 |
| `E2_LOGIC_REVIEW` | RawMD → 推理核查报告 | 单独选，API、命令行、本机都行 |

一个任务走哪几个节点，由它的处理计划定。计划写在工作流定义里（`processing_plan: {version, kind}`，定义格式 `MemoriveCoreWorkflowDefinition-v3`），`nodes` 只列这次要走的节点；09 每种计划都有：

| 计划 `kind` | 版本 | 节点 | 09 交人看的 |
|---|---|---|---|
| `base_card` 基础卡 | 1 | 01、（`E2_DATA_REVIEW`）、02–05、09 | 卡片 |
| `card_with_analysis` 卡片加分析 | 1 | 九个，新任务多 `E2_DATA_REVIEW` | 卡片、分析 |
| `analysis_for_card` 补分析 | 2 | 06、07、08、09，用另一个任务交出的卡（[3.4](#34-分析)） | 分析 |

计划只从设置里 07 的开关来（`workflow.nodes[analysis].enabled`），收件箱没有按篇的选项。新装默认关，做基础卡。此前的版本都做分析，所以设置迁到 v8 时把分析设为开（`keep_analysis_on`），迁移收据记 `analysis_kept_on`。升级时旧资料夹里有东西、设置文件却不在（比如升级前删掉了 `settings.json`），`update_maintenance` 也写一份分析开着的（`settings_initialized_for_upgrade`）。只有新装，或不经升级、自己删掉设置文件的，用默认。

第一次派发成功时，计划随工作流定义、模型快照、提示词版本冻结进任务；重启、续跑、重试、回退都用冻结的这份，之后改设置不影响它。开工前的就绪检查只查这份计划用得到的节点，没配好的模型这次用不到就不挡。运行中只能对还没开始的节点做本次覆盖（`TaskControlStore`）。没有计划的旧定义按形状读：九个节点或多数值核查的十个，读成版本 0 的卡片加分析，能续跑，前缀编号不变；v1.01 以前开发版的八节点任务只读，续跑、重试报 `CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED`；不认识的计划版本拒绝（`CORE_PROCESSING_PLAN_VERSION_UNSUPPORTED`）。一篇论文同时只跑一个任务；不同论文的不同节点在各自的队里并行，总容量 9。

**一篇的结果**由 `documents/workflow/outcome.py` 按任务读一次，「当前任务」、收件箱、资料库都用这一份。交付记录 `worker_result.json` 的 `metrics` 记计划的版本和种类、04 和 08 的结果、卡片引用 `card_ref`、分析版本 `analysis_versions[]`。结果和设置的流程不同，有四种：

| 状态 | 记法 | 页面写 |
|---|---|---|
| 按计划未做 | `analysis_disposition=NOT_PLANNED` | 基础卡 |
| 用户跳过 | 跑到这一步时按设置跳过，记 `checks[节点].outcome=SKIPPED_BY_USER`；设置里关着、还没有核对记录的，记 `SET_TO_SKIP`，`chosen_in` 为 `TASK`（本次覆盖）或 `WORKFLOW`（流程设置） | 跳过核对 |
| 失败 | `control_state=FAILED`，`failed_node_id` 指出错的节点；步骤都做完、交到资料库时出错的记 `failure_stage=delivery`，不指节点 | 出错的那一步；交付失败 |
| 丢失 | `products[产物].availability=MISSING`：`BINDING_MISSING` 是没登记，`FILE_MISSING` 是登记了而文件不在；存放位置接不上记 `OFFLINE` | 缺 n 个文件；位置打不开 |

该有哪些产物按计划算（`expected_products`）；丢失对着现在的存放位置查，记下查的时间。

### 3.2 转换、清理、切段、向量

**PDF**（`processing/engines/pdfium/`）：PDFium 逐页取字 → 按字体整体判定没有映射的字形 → 去页眉、页码、行号 → 认表格 → 写标题、段落、表。每页前有 `<!-- memorive:page:N -->`，后面每一步都保留，引用的页码只从这里来。

字形按三类判：内嵌字体程序的 SHA-256 在审过的表里，照表读，哪怕 PDF 自己的映射不对；没有映射的文字字体，字母分布像欧洲语言时按 Adobe StandardEncoding 读，记为推断；其余写 U+FFFD。

| 页的情况 | 处理 |
|---|---|
| 没有文字、每页不足 50 字、U+FFFD 超过 20%、隐藏的 OCR 层、空格处画了字 | 200 dpi 出图交给读图模型 |
| 读图成功 | 按“来源、图、提示词、模型”缓存，重做不再付费 |
| 没有读图模型而整篇像扫描件 | 停下说明，不拿半份往下走 |
| 旧字体、PDFium 打不开 | 有 Memorive-PDF 时走请求文件、应答文件，否则用 PDFium 的结果或拒绝 |

Memorive-PDF 是单独的程序（AGPL，PyMuPDF），主程序不引用它的任何代码。Word、PowerPoint、Excel、文本走 markitdown。

**清理**：只删每页首尾 2 行内、不超过 80 字、跨页重复的行；只在普通段落内接行，不跨页标记、标题、表、列表、图注、公式；每类删了多少写进 `clean_report`。**切段**（schema 7）：按节、段、表、图注切，不限长度，不切进表和句子；相邻两页列相同、后一半重复表头的表合成一段，带页区间；`10<sup>15</sup>` 写成 `10^15`。每段带编号、哈希、节路径、页码。

**向量**：整篇在内存里算完、查完再写，中途失败不留半篇。同一个集合不许混两种向量模型。写两处：Chroma 给 06 用，库在单独下载的向量组件里（[9.5](#95-安装卸载再装)）；`chunk_vectors.sqlite3` 给研究检索用（单位长度、半精度，连同段文字，这样查询不碰 Chroma，也不用打开可能在别的盘上的产物）。

### 3.3 卡片

三次调用：六个核心字段、`key_data`、附加块。

| 部分 | 结构 |
|---|---|
| 核心 | `research_question`、`research_object[]`、`method[]`、`key_results`、`author_conclusion`、`boundary_conditions[]` |
| 锚点 | `source_anchor.by_field[字段] = [{chunk_id, quote, section_page, items}]`；列表字段的锚点用 `items` 写明它支持哪几项（卡片格式 v7） |
| `key_data[]` | `{value, unit, metric, sample, stat, quote, chunk_id, needs_review}` |
| 附加 | 比较（每组带自己的锚点）、作者说的局限和展望（带原文引文）、术语、引文 |

`chunk_id` 由模型写，`section_page` 由程序从段的元数据查。编号不存在时发一次定向修复，还错就去掉那个锚点；一个字段一个锚点都不剩，整张卡不收。每个锚点都要有原文引文，缺的回到那一段再抄一次；一句原话支持不了的留空，写明原因（`quote_gap`）。`key_data` 失败同样不收。附加块失败只丢附加块。长论文按模型容量分段，最多 64 段、两层拆分，各段的事实合并后再成卡。

**核对（04）** 分首查和终查两遍，回复格式不合格各最多再问两次，内容多的卡分批查。列表的每一项只对着自己的锚点查；关键数字和“论文没写”的说法对着全篇查；比较对着列出这几组的表查，表题和列名一起给。规则：

| | 违规 | | 违规 |
|---|---|---|---|
| R1 | 断言强度变了 | R6 | 研究对象和表征样品混了 |
| R2 | 漏了会改变方法的步骤、组别 | R7 | 实义术语换成别的概念 |
| R3 | 数、范围、±、n、显著性变了 | R8 | 给的段支持不了 |
| R4 | 对象、阶段、样本、对照的范围变了 | R9 | 明确改写或编造 |
| R5 | 条件、限定变了 | | |

每条违规要归到 `direct_conflict`、`explicit_omission`、`missing_from_given_chunks` 之一，前两种必须给卡和原文的逐字引文，程序再核对引文确实存在。第三种只算 R8，表示锚点可疑，不表示全篇没有。发现的问题合成一份白名单修复，发回原模型一次，再由同一个核对者只看差异；不重写整卡。修复把一项改成了回答别的问题（比如换了指标），就不采用，原来的一项带着疑问留给人看。

**比较的表内核对**（`card_review/comparison_checks.py`）不调用模型，只标记，不改数字。比较项写的是一种条件、数却在另一种条件的表里时标成待核，写明两边的数和表号（`card_review/table_conditions.py`）。条件没有词表，从两张表的表题和同一列表头的差别里得出，数字要连着旁边的词认，如 pH 7、ESI(−)；数值看单位和舍入。看的是全文有编号的表，行名和列名要相同。表里自己写明的差值也重新算一遍。怎样认行名、列名和表题，和单句核对共用 `documents/processing/table_words.py`。

**准入（05）** 把结果变成每项的可信程度：`verified`（真核过且无违规，唯一可以直接引用的）、`anchor_uncertain`、`flagged`、`unknown`。核对有误报，所以违规只改标记，不删卡；只有核对本身反复失败，或人拒绝，卡才隔离。写卡和核对是同一家时，可信度记低，页面一直挂提醒。

### 3.4 分析

**06** 从原文取候选，启用 02 时沿用其向量空间，已知索引读取故障时回到原文，装成材料包：给反例留 3 个位置，先装受保护的反例，再按权重装其余；整块装或整块丢，不截断；`estimated_tokens ≤ token_hard_limit` 恒成立，上限按所选分析模型的容量算，装不下的记进消息。**07** 对一组固定的问题作答，结论带 `chunk_id`。**08** 只给结论和它引的段，不给全文和推理，要模型反驳；争议分 `overstatement`、`distortion`、`unsupported`、`out_of_scope`。它不改卡片状态。

**补分析**（`documents/workflow/card_analysis.py`）对一张已交付的卡问一个问题，另开一个任务，计划 `analysis_for_card`。收件箱里记一条 `CARD_ANALYSIS`，指向那张卡，不带文件；派发意图冻结问题的原话（最多 4000 字）、卡和同一任务的片段（按任务、产物、哈希），以及卡的任务用的向量模型。worker 先把卡和片段按哈希抄进新任务自己的文件夹（`card_analysis_input`），执行器只读这两份抄件；文件不在或变了，任务停在第一步并写明原因。卡的任务用的向量模型和现在设置的相同，06 才用向量，否则只用片段，原因记进 06 的配置。

- **请求**：`inbox.request_card_analysis` 带一个请求键。同一个键、同一张卡和片段、同一个问题，返回第一次的回执；换了卡、片段或问题，报 `CARD_ANALYSIS_REQUEST_CONFLICT`。再问一次就是新键、新任务、新的分析版本。07（或开着的 08）没有可用的模型时，回 `NOT_READY` 和缺的是什么（`MODEL_NOT_CONFIGURED`、`MODEL_CREDENTIAL_MISSING`），什么也不留；卡的任务给不出卡或片段，拒绝并给原因（`CARD_ANALYSIS_…`）。`inbox.card_analysis_readiness` 的 `analysis_on` 是设置里 07 的开关，只决定桌面上出不出问题框，Agent 的请求不因它被拒。
- **版本**：每个补分析任务交出自己的材料包、分析、核对和 09 的复核包，在 `worker_result.json` 的 `analysis_versions` 里记下依据的卡（`based_on_card`：论文、任务、产物、哈希）。资料库按它把版本挂在卡下面。版本以任务和哈希为准，两次写出同样的文字也是两个版本；依据的卡已不是这篇现在显示的那张时，标「依据旧版卡片」，照样列着。复核确认过、文件还在的版本离开补分析一节，并进这篇的文件列表，排在卡片自己的文件之后、RawMD 这些辅助文件之前，写 Analysis.md 和生成时间。
- **卡不动**：卡的任务的文件、绑定、复核都不改，卡的哈希不变。补分析的确认按版本（任务和哈希）单独记在复核状态文件的 `subjects` 下：确认它不算确认卡，卡的确认也不覆盖它。

### 3.5 两项核查

**数值核查**（`data_review/engine.py`）不用模型，全程 `Decimal` / `Fraction`，带取整区间比较。固定上限写在 `data_review/policy.py`，不进设置：文本 4,000,000 字节、数值 20,000 个、每篇规则合计 200 条、一次计算 20 秒（每一步查一次是否超时）。结果五种：相容、不相容、信息不足、输入问题、不适用。颜色：有不相容为黄；至少完成一项、没有受限、全相容为绿；否则无色。

自动规则只来自写明的语法，分五个来源：印刷算式 `printed_arithmetic`（原文写出的加减乘除）；比例表 `table_percentage`（未加权的计数、分母、百分比三列，或 `n/N (%)` 单元格，表注说加权的跳过）；p 值取值范围 `p_domain`（明确标为 p 的正文或表列在 0–1）；SD、SE 取值范围 `spread_domain`（标为 SD、SE、SEM 的表列不为负）；写明的 `SE = SD/√n` `explicit_sd_se`（同一段写出公式和三个值）。开哪几个来源、每篇最多自动核查多少项（1–200），在设置「当前流程模型映射」的 D 节点改，存为 `settings.workflow.numeric_review`，默认全开、200。新任务派发时，这份选择连同规则版本 `ExplicitNumericRules-v7`、格式版本 `LiteralNumericFormats-v6` 冻结进 `workflow_config.numeric_review_policy`（策略版本 1），计算时读冻结的这份。v2.10 以前的任务没有这份策略，按全部来源、200 条算；版本号和程序对不上的策略拒绝计算（`NUMERIC_REVIEW_POLICY_UNSUPPORTED`），旧任务不按新规则重算。

人绑定的规则在收件箱这一篇的「数值核查规则」里填，随收件箱条目保存（`data_review_bindings`），不受设置里的来源开关影响，并先占 200 条的额度：自动规则最多取「每篇上限」和「200 减人工条数」中较小的一个；人工规则和某条自动规则同号时顶替它。每个数值要填原样写法和能唯一找到它的原文片段。规则共十种，印刷算式和取值范围只由程序生成，下面八种可以由人绑定，条件不填的记信息不足：

| 规则 | 数值 | 适用条件 |
|---|---|---|
| 比例与计数 `percentage` | 计数、分母、百分比 | 未加权计数 |
| 分项合计 `sum` | 各分项、合计 | 各部分互斥，各部分穷尽总体 |
| SD / SE 关系 `sd_se` | SD、SE、n | SE 定义：独立、等权均值 |
| 同一量交叉核对 `cross` | 两处数值 | 明确为同一量 |
| 离散量均值 `grid_mean` | 均值、n | 离散步长、起点、等权 |
| 统计量与 p 值 `test_p` | 统计量、p | 分布（正态、t、卡方、F）、尾部（双侧、上尾、下尾）、校正（只有未校正）；t 和卡方要自由度，F 要分子、分母自由度 |
| 置信区间与 p 值 `ci_p` | 区间下限、上限、p | 检验与区间的关系（只核由同一双侧检验反演的区间）、显著性水平、原假设值 |
| 原始数值摘要 `raw_summary` | 原始数值；可选报告的样本量、均值、标准差 | 缺失值处理（无缺失）、权重（等权）、标准差定义（样本或总体）；和报告值比，要确认原始值是该摘要全部的精确输入 |

每种还要选舍入方式：四舍五入、向零截断、未舍入。报告记下所用的设置，以及每个来源找到、选入、因上限未查、被人工顶替的条数。

**逻辑分析**（`data_review/logic.py`）按容量选一种请求：全文；全文装不下但去重后装得下，用无损的行片段字典；再不行切成最多 64 段，另发一轮跨段比较，只带各段清单和选中的原文行。每条发现要引原文行，程序逐字核对。`PRIORITY` 需要写明条件、两处不同的段落、影响到主要结论、备选解释已排除、不缺材料，少一样降为 `CLARIFY` 并写原因。有 `PRIORITY` 为红，有 `CLARIFY` 为黄，受限无色，否则绿。本机模型的请求不超过 24,000 字节，按需设上下文，回来看它报告读了多少 token，不够就算没查过。数值核查的结果作为线索带进请求，数量封顶 24 条。

两份报告的意见另存，报告本身哈希封存，不可改。

每次发布的报告存为论文文件夹里的 `checks/history/<报告号>.md`，任务绑定的、资料库列的都是这份；最新一份另写到 `checks/data.md`、`checks/logic.md`。较早版本发布的存在产物旁边，名为 `<报告号>.md`，照旧读取。资料库把数值核查报告列为 DataReview.md，逻辑核查报告列为逻辑分析报告.md，只是显示的名字，文件和内容不动。报告后面的标签是一个短词：未见疑点（绿）、需澄清（黄）、重要疑点（红）、核查受限（不分红黄绿）、已过时（报告对应的输入或任务版本变了）；整句在悬停提示里。

### 3.6 停、重试、重来

见 [10.5](#105-任务库和状态机)、[10.6](#106-断点续跑)。节点内：暂时的错误按设的次数重试（[第 7 章](#7-模型怎么调用)）；输出到长度上限不重试；取消在下一次调用前生效，已经发出的等它回来，计费照记。

| 任务没有正常结束时 | 规则 |
|---|---|
| 换模型重试 | 失败的节点可以换模型再 `current_task.retry`：新任务从检查点接，覆盖只写进这一个任务（`core_task_controls/`） |
| 删掉失败的任务 | `current_task.delete_failed` 先调 `inbox.release_failed`：条目回到 `QUEUED`、不派发，下一次打开自动执行时按当时的设置开始；重做链上有成功过的任务，条目记 `HANDED_OFF` 并指回那一个 |
| 资料库 | 只投影核查报告（`partial_result`），状态写执行异常、已取消、已暂停或处理中，没有确认 |

### 3.7 卡片版本、条目和旁边的取舍

**版本**（`documents/library/card_versions.py`）。任务每交付一张卡，就登记成这篇论文的一个版本，存在 `library/card_versions/<原件哈希>/`：`paper.json` 列版本和当前的一版，`v/` 里一版两份文件。版本号是卡片引用的哈希，同一张卡交两次还是一版。登记在任务成功以后做，失败不影响卡片，任务标「登记待补」，刷新资料库时补上，不调用模型。3.00 以前做的卡在第一次正常启动时登记一次，也不调用模型。项目读的是它收进来的那张卡对应的一版，后来的新卡不替换它。

**条目**（`documents/card_distillation/entries.py`）。一个关键数字、一条局限、一组比较是一个条目，编号在第一次出现的那一版定下。后来的卡只在两边都恰好有一个条目落在原文同一处时沿用编号：关键数字看同一张表的同一格，文字条目看引的是不是同一段。对不上的给新编号，并列出可能对应的旧条目。

**取舍**（`research/workspace/entry_notes.py`）。人写在条目旁边的话，属于一个项目，存成 `records/entry_note.jsonl`。新卡里还有那个编号，取舍就跟过去；没有就放在卡片最后等人重新关联，程序不猜。卡片、索引和 Agent 的方法都不读它。

**Agent 交回的卡**（`documents/library/agent_cards.py`、`research/workspace/card_drafts.py`）。每一项要带论文原话，桌面端在这篇的段里逐条找；数字还要完整出现在自己的引文里。全找到才准入，可信程度全部是 `unknown`，登记成一版而不设为当前。人打开看过、采用以后（`library.confirm_card_version`），才成为当前卡，并进入那个项目；换下的一版留着，能换回去。全程不调用模型。

**代码和测试。** `memorive/documents/`；`tests/modules/document_processing/`、`tests/test_pdf_reading.py`、`tests/test_storage_moves.py`、`tests/test_literature_review_flow.py`、`tests/test_logic_review_checks.py`、`tests/modules/evidence_review/test_repair_flow.py`、`tests/test_card_entries.py`、`tests/test_card_entry_versions.py`、`tests/test_entry_notes.py`、`tests/test_card_drafts.py`。

## 4 一个问题怎么回答

### 4.1 资料和片段

| 资料 | 来源 |
|---|---|
| `original`、`cleaned`、`card`、`analysis` | 论文的四种产物，加进项目时一起进 |
| `paper`、`document`、`note`、`annotation`、`bibliography` | Obsidian、Zotero、文件夹连接 |
| 附件 | 某个对话自己的 |
| `confirmed_knowledge` | 人确认的结论 |

片段按整行切，到 1800 字收口，遇页标记断开。编号是 `ev_` 加 SHA-256（资料、文档哈希、页、起止行）的前 32 位，所以文件一变，编号就变。`EvidenceIndex.read` 是唯一的读法：资料在用、连接开着、文件和原件的哈希没变、父片段递归有效，`expected_hash` 给了就要相等。失败的种类：`EVIDENCE_NOT_FOUND`、`EVIDENCE_INACTIVE`、`EVIDENCE_STALE`、`EVIDENCE_VERSION_CONFLICT`、`EVIDENCE_CYCLE`。一次任务里每个文件只哈希一次。

临时对话的资料只在那个对话里，不进别的对话、不给 Agent、不写公开事件。

项目连着的文件夹不用人去刷新（`memo.index_refresh`）：打开资料栏、窗口回到前台、Memorive 自己改了项目资料以后，都会重看一遍。大小和修改时间没变的文件不重读，片段被读到时照旧核哈希。读不了的用固定的代码列出来（`ENCRYPTED`、`TOO_LARGE`、`NEEDS_OCR` 等），页面写成话，旁边能重试。

### 4.2 七步

![图 4](figures/d-answer.jpg)

*图 4　一个问题的七步。只有三步会发东西出去，用本机模型时这三步也不出这台电脑。*

| 步 | 函数 | 要点 |
|---|---|---|
| 1 | `AnswerVersions.enqueue` | 冻结模型快照、风格、记忆、资料范围、对话路径，写 `QUEUED` 任务 |
| 2 | `AnswerJob.start` | 取消和关闭检查，转 `RUNNING` |
| 3 | `gather_evidence` | 检索词 → 检索 → 装填；比较类问题不足两篇，`TENSION_NEEDS_TWO_PAPERS` |
| 4 | `build_request` | 片段编号写进 schema 的 `enum`，复核装得下、没变 |
| 5 | `ask_model` | 走[第 7 章](#7-模型怎么调用)的出口；没有模型时列前 8 段 |
| 6 | `check_answer` | `answer_fault`：不是对象、缺字段、空、引了没给的 |
| 7 | `save_answer` | 复核输入没变，回答、引用、用量、覆盖情况一个事务写完 |

取消立刻标 `CANCELLED`，步骤之间检查；已发出的调用回来后丢弃，用量记 `late_usage`。重启时 `QUEUED`、`RUNNING` 变 `INTERRUPTED`；若设置服务留着那份快照的结果，用当时的证据走正常步骤补存，不重发。

**版本树。** 问题记 `parent_answer_id`，回答记 `question_id`，同一个问题可以有多份回答；`selected_answers` 决定显示哪条路径。从较早的问题重试就开一条分支。

### 4.3 检索

**检索词**（`search_words.py`）：一次低思考的请求，发问题、前面的提问和资料语言，不发资料；要资料语言里的词，最多 24 个，多数不是那种文字时再要一次。失败就用问题自己的词。

**分词**：数字带小数和百分号，`L192F`、`QR-7714` 这类编号整个保留，中文和假名两字一组，英文取词干。

**打分**：片段切成 600 字、步长 450 的小块，前面接标题。BM25（`k1 = 1.2`，`b = 0.6`），片段取最好的小块。

![图 5](figures/d-merge.jpg)

*图 5　把各路检索结果按名次合成一份，再按权重调一次顺序。*

| 路 | 内容 | 何时有 |
|---|---|---|
| 词 | 问题的词加检索词；有向量而没有检索词时，只用稀有词，免得常用词冲淡 | 总有 |
| 向量 | 问题对小块的余弦；没有向量的片段，在这一路用它的词名次 | 有向量 |
| 稀有词 | 出现在不超过 1%（至少 3 个）小块里的词 | 有检索词且有稀有词 |

合并：`Σ 1/(60+名次) × 61/路数`，某一路得分为 0 的不计。取前 64，再补每份文档的首段（指定资料时两段），封顶 96 个候选。

默认跟随 02。关闭后按文字检索，单独选用的研究模型仍生效。小块的向量是它所含各段向量按重叠占比的加权平均（连续三词相同才算同一处，占比不足 `0.3` 不取）。30 篇真论文 23 个问题、120 篇编造论文 120 个问题上，与直接嵌入小块效果相当；取最近单段则明显差，短段会排得过高。也可以另选向量模型：本机的自动补算，云端的要人点。问题本身是否发给 02 的服务，由对话所用模型是不是云端决定。

**权重**：

| 组 | 信号（默认权重） |
|---|---|
| 相关 | 合并后的名次 `.45`、语义打分 `.20` |
| 权威 | 手动 `.15`、来源规则 `.10`、笔记 `.07`、被引 `.03` |

缺失的信号只在组内重新归一；权威组全缺取中性 `.5`。派生资料乘 `.65`（综合）、`.8`（概念）、`.95`（批注）。项目打开「记录近期问题」时，最近 30 天问过的词最多加 8%，半衰 7 天。语义打分可选，只看前 32 个。命中反例且排在外面的，换进最后一个位置。一次给回答 24 段，每份文档至多 6 段；四词串重合超过 60% 的算重复。权重只改顺序。

**预设和范围**（`research/ranking/research_policy.py`）：普通模式给四个预设，六个数依次是名次、语义、手动、来源规则、笔记、被引的百分比。

| 预设 | 权重 |
|---|---|
| 均衡研究（默认） | 45 / 20 / 15 / 10 / 7 / 3 |
| 原文定位 | 60 / 15 / 5 / 10 / 7 / 3 |
| 跨篇比较 | 40 / 30 / 10 / 10 / 5 / 5 |
| 积累复用 | 35 / 25 / 20 / 10 / 7 / 3 |

高级配置里自己调，合计要 100，每项有上下限：名次 30–60、语义 10–30、手动 5–25、来源规则 5–20、笔记 0–15、被引 0–10，相关组合计 60–85。全局一份，项目可以另存一份，也可以跟随全局。每次保存记一版历史和一条 `DECISION_LOG_WEIGHT_POLICY_CHANGED` 事件。

**一个项目的论文检索**（`research/workspace/search_preferences.py`）。Agent 按论文查时（[11.4](#114-查资料)）另有四项：`paper_limit`（默认 8）、`excerpts_per_paper`（默认 2）、`preset`、`use_recent_interests`。项目只存自己定过的，其余现查现继承。改动先预览改前改后，带着预览给的依据才能存；依据变了拒绝（`PREVIEW_STALE`）。每次改动留一行，可以撤销；同一项后来又改过的，撤销不写，两个值都给出来。在设置页改了项目的权重，预设在同一个事务里让位。研究问答不受这四项影响。

### 4.4 装填

预算：省用量 16,000 字，均衡 40,000，详尽 64,000；本机模型在均衡档是 24,000。前 4 段整段放，其余放命中的那一块（前后各扩 120 字到句界）；资料不超过 32 份时，它们的全部页也作候选，占预算一半，按“每份先放一条主要发现，再放限定和条件，再按页分散”挑选；还有余量时把部分换成整段。最近对话条数跟着档位 4、8、16，更早的压成带来源的摘要。

### 4.5 没有资料

检索一段都没留下时换一套规则和 schema（`no_material.py`）：说缺什么、什么资料能回答，另可有一段 `[AI]` 背景，折叠显示、不可引用、不产生知识草稿。两段里含数字的句子一律删除，名字里的数字（ResNet-34）和问题自己的数字除外。

### 4.6 逐条核对

按需、单独付费（`answer_evidence.py`）。核对者必须是可识别的另一个模型家族。程序先把句子拆成原子，绑上它引的片段，标出句中数字是否在原文里；模型判 `SUPPORTED`、`PARTIAL`、`CONFLICT` 等，凡判支持的必须给片段，引文由程序再核。句子和引文不是同一种语言时，只核数字和单位（`_compare`），有一个对不上就落到“需复核”。

### 4.7 知识

草稿：标题、主张、适用范围、限制，1 到 24 个片段。状态 `review_pending → active / rejected`，`active → retracted`。接受时写一份 Markdown，登记它和所引来源，加进索引。修订是指向前任的新草稿，接受后前任退下。片段或来源变了，它在检索里即时失效；默认 180 天提醒复核。

每一版存着提出的理由、提出者和人的每次决定（采用、驳回、撤回，带时间和理由）。`judgment_history.py` 按一条知识把各版串起来读给「知识」栏和 Agent，所引的片段当场重读；没写过理由的就是 `null`，不补。

**代码和测试。** `memorive/research/workspace/`、`research/ranking/`；`tests/test_research_qa_flow.py`、`tests/test_research_search.py`、`tests/test_answer_saves.py`、`tests/test_answer_followups.py`、`tests/test_evidence_index.py`、`tests/test_search_preferences.py`、`tests/test_judgment_history.py`。

## 5 怎么找到新东西

周期报告照常使用。文献发现和 AI 近况从 3.00 起没有界面入口，代码和已有的结果留着，下面照代码写。

三种运行由研究运行时（`memorive/research/runtime.py`）一次跑一件。每次一个文件夹 `research/runs/<id>/`：`request.json`、`state.json`、`result.json`、`result.md`；完成后进资料库、发消息。阶段是 `QUEUED → COLLECTING → COMPOSING → PUBLISHING → NOTIFYING`。投递失败只修复投递，不重新检索、不重新调用模型。

| | 文献发现 | 周期报告 | AI 近况 |
|---|---|---|---|
| 谁触发 | 人，或每 1–365 天 | 有成果的周期 | 人 |
| 输入 | 确认过的方向的检索式 | 一个日、周、月里的变化 | 三个固定的官方地址 |
| 模型 | 无 | 一次，只有失败时不调用 | 一次 |
| 程序核什么 | 书目身份、上限 | 变化先由程序列出 | 来源编号、链接 |
| 部分失败 | 收到的留下 | 错过的下次补 | 链接没通过不发布 |

### 5.1 以前找到的研究机会

3.00 起不再查找研究机会，回答和交给 Agent 的任务也不再索取，查找用的代码和指令已经删掉。以前版本写下的账本 `research/opportunities.json` 照旧读取（`opportunities/runs.py`），周报列出其中的来源分歧和条件差异，忽略过的不列；读取不改原件。

### 5.2 文献发现

检索式按方向展开（`directions.py`、`query_plan.py`），所有种子和翻页共用一份固定的请求预算（`acquisition.py`）。身份解析先认 DOI、arXiv、PMID，再看题名、作者；预印本、会议版、正式版、作者稿之间登记版本关系；标识冲突的只标记，不自动合并（`identity.py`）。资料库有身份索引（`work_index.py`），查有没有不用开 PDF。一批由五条通道（`CORE`、`ADJACENT`、`BRIDGE`、`HORIZON`、`COVERAGE_REPAIR`）按权重组成，再按作者、机构、期刊、来源、方向的上限裁；同样的输入得到同样的一批。反馈是只追加的账本，没点、超时、没决定不算信号；弹回只由正式新版、可合法获取、更正撤稿、重要引用变化等触发，标题和格式的变动不算。

### 5.3 周期报告、AI 近况

报告按 Asia/Shanghai 切日、周（周一到周一）、自然月。成果是处理、精炼、失败、分歧；读过、点过、收到题录不算。AI 近况只取 OpenAI、Google DeepMind 的 RSS 和 Claude Code 的 GitHub 发布，单个正文不超过 2,000,000 字节，不搜索、不带密钥；每条必须引来源编号。

**代码和测试。** `memorive/research/opportunities/`、`discovery/`、`recommendations/`、`reports/`、`briefing/`；`tests/test_research_discovery_feedback.py`、`tests/modules/literature_discovery/`、`tests/test_receiving_schedule_and_report_windows.py`、`tests/test_briefing_sources.py`。

## 6 对话怎么整理

### 6.1 来源和档案

| 来源 | 路径 |
|---|---|
| Codex、Claude Code 的本机会话 | 只读它们的会话文件；Codex 只有索引时按文件名里的会话号找（`controller/local_cli.py`） |
| 网页对话 | 浏览器插件录制 → 下载文件夹 → 导入（`companion/`） |
| 导出文件 | DeepSeek 官方导出、Google Takeout 等（`archive/importers.py`） |

档案是 SQLite（`conversations`、`messages`、`revisions`、`sync_runs`、`capture_aliases`）。导入从不删已有的；同一对话再录，是它的新修订。

### 6.2 录制

长对话的网站只渲染可见窗口，插件一屏一屏读，把窗口拼成一段（`extension/recording.js`）。身份、顺序、连续性分开判断：

![图 6](figures/d-record.jpg)

*图 6　一屏一屏地录：相邻两屏重叠的地方用来接上，接不上的说明，不猜。*

1. 有站点消息编号（`source_key`）：编号相同即同一条，文字可以变长。
2. 有站点顺序号：按顺序号认，也按它定位。
3. 两样都没有：按角色和文字，且只有窗口与已录部分的重叠“恰好有一处对得上”才接；重叠区每一对都要相同，窗口里任何有编号的行不能出现在别处。末行是还在生成的回答时允许互为前缀。

对不上的开新片段，后面的窗口同时重叠两段时并起来；对得上多处的跳过，等下一屏。相同文字、共同开头、重复短答单独都不算证据。插件是 Manifest V3，权限只有 `activeTab`、`alarms`、`scripting`、`downloads` 和名单里的站点（名单只在 `site_profiles.py` 写一处，生成插件时由脚本写进去），不读 Cookie，不调站点接口。

### 6.3 精炼

一次请求。消息编成 `m1…`，先遮蔽密钥、Bearer、邮箱、Cookie（`redaction.py`），要求返回概况和若干条目，每条带种类、一句话和所依据的消息号。程序再核（`brief.py`）：上限 60 条、每条 2,000 字、概况 4,000 字；关掉的栏去掉；`decision`、`next_step` 没引用户消息的改成 `ai_suggestion`；条目里的数字在所引消息里找不到，标 `NUMBER_NOT_IN_SOURCE`；结果再遮蔽一遍。存成草稿，等人确认。

规则放程序里，是因为“别把 AI 的话当成用户的决定”能用规则查，写在提示词里靠不住。

### 6.4 版本和恢复

每次精炼是一份新草稿；人的改动（措辞、采纳、结论、撤销）另记编辑记录，可读的 Markdown 重写，机器的 JSON 不动。是否需要重炼看会话身份、范围和消息序列，改标题、重新同步不算。排队的会话是收件箱里的一条，重启仍在；启动时，草稿已写出的任务按完成收尾，其余按中断处理。

**代码和测试。** `memorive/sessions/`；`tests/test_refinement_*.py`、`tests/test_browser_capture_*.py`、`tests/test_session_*.py`。

## 7 模型怎么调用

### 7.1 一个出口，三条路

所有请求从 `memorive/models/validation/runner.py` 发出：对话走 `_send_api`、`_send_cli`、`_send_local`，向量、读图、重排各有入口。

| 路 | 协议和约束 |
|---|---|
| API | OpenAI、OpenAI 兼容、Anthropic、Gemini，含流式；地址只收公网 HTTPS，拒绝回环、内网、带账号、带查询串的；自带根证书加系统根证书；代理：无、系统（含 PAC）、手填 |
| 命令行 | Codex、Claude Code、Gemini CLI、Qwen Code、Kimi Code、CodeBuddy、Copilot CLI，参数逐个给，不经 shell，能关的工具都关掉；自定义工具用声明式模板（占位符 8 种，不猜品牌，不执行表达式），先过能力检验 |
| 本机 | Ollama、LM Studio、vLLM、llama.cpp 等，只收回环；先发现、核对摘要，不跑模型；上下文按请求需要加载 |

回复长度不按猜的数截：取模型、服务、运行时三者声明的交集，都没有就用服务商默认。

### 7.2 中转站

中转站是“接口格式 + HTTPS 地址”的普通 API 服务，没有专门分支：选 OpenAI、Anthropic 或 Gemini 兼容，填它给的地址（写到 `/v1`、`/models`、`/chat/completions`、`/messages` 都认，程序换算成目录和对话两个地址）。能用要满足三条，缺一条就明确失败：

| 条件 | 不满足时 |
|---|---|
| 有模型目录，填的模型 ID 在里面 | `API_MODEL_NOT_LISTED`，列出目录里的供选 |
| 回复里写着模型名，且与填的一致 | `STRUCTURED_CHAT_RETURNED_MODEL_MISMATCH`、`…_MISSING` |
| 回复带 token 用量（处理、问答、报告、考试都要） | `STRUCTURED_CHAT_TOKEN_EVIDENCE_MISSING` |

第二条挡得住“报了别的名字”，挡不住“名字照写、模型换了”。后一种程序看不出来。费用以它的账单为准。发给中转站的内容经过它；它把请求转给谁，程序看不到，收据里的去向写 `PROVIDER_MANAGED_UNDISCLOSED`。

**三种设置模式。**「模型服务与 API」的普通、高级、开发者模式改的是 `model_services` 里同一条记录，模式只决定露出哪些字段（`desktop/settings/contracts.py`）。高级模式多三个字段和「预览请求」（只拼不发）：推理强度 `api_reasoning`（空着跟随模型；on、off、强度词，或当作思考预算的数字）、最大输出 `user_max_output_tokens`、认证方式 `api_auth_mode`（`AUTO` 按接口格式，`BEARER` 用 `Authorization`，`API_KEY` 用 `x-api-key`）。开发者模式再多两样：额外请求头 `api_header_refs`，值只能是凭据引用，`authorization`、`x-api-key`、`host` 这类请求头不许填；请求模板 `api_request_template`（`models/validation/request_template.py`），一个 JSON 请求体，占位符是双花括号包住的 `model`、`prompt`、`schema`、`messages`、`max_output_tokens` 五个，只替换整个值，可加 `text_pointer`（JSON Pointer）指出回复里的文字在哪。模板里的模型名必须等于所选模型，输出上限取模板与程序中的较小值；Anthropic 必须有 `max_tokens`。用了模板，推理强度不再另加，请求体以模板为准。这些字段从下一个任务起生效，已排队的任务用排队时的快照。

### 7.3 快照和发一次

研究问答、报告、AI 近况、检索向量、读图分两步（`memorive/models/execution/runs.py`）：

1. `freeze`：把选中的服务和模型配置连同设置修订号写成 `<sha256>.json`，文件名就是内容哈希。
2. `execute`：先以独占方式建 `<sha256>.attempt.json` 并 fsync，再发；结果写 `<sha256>.result.json`。尝试文件永不删除，所以一份快照至多发一次，取消、崩溃、丢回复都一样。

崩溃后，有结果的用当时的证据补存，没有结果的等人点，不自动重付。

### 7.4 重试

| 情况 | 再发 |
|---|---|
| HTTP 408、429、500、502、503、504，超时、断线、限流 | 会 |
| 流到一半断开 | 会，可能多收一次费；半截输出不算成功 |
| 正常结束但 JSON 不完整、回答为空 | 会 |
| 到了输出上限 | 处理步骤不会；研究问答说一次“写短些”再发 |
| 鉴权、拒绝、schema 不支持 | 不会 |

间隔 1、2、4……秒，至多 30 秒，等待中可取消。研究问答最多三次，内容不合格也算在内，并把问题告诉模型，不把错的原文发回去。处理步骤 0–10 次，默认 2。规则只有 `execution/retry.py` 一处。

### 7.5 调用记录

每次调用两层记录（`models/calls/ledger.py`）：`executions/` 一次逻辑执行，`transport/` 每次物理请求，各有 `pre`、`post`。`pre` 用独占新建加 fsync，写不下去就不发送。内容是模型、用途、任务、节点、行为哈希、请求和回复的哈希、字节数、用量、状态、时间；没有提示词、请求头、输出。记录和价格证据照旧保存，页面不显示费用和 tokens；工作日志从这些记录里数每个任务调用了几次（`desktop/work_log/call_counts.py`），读不全的标为不完整。

### 7.6 排队

`task_scheduler/categories.sqlite3` 一条先来先做的队列，窗口、服务、Agent 进程共用：论文处理、问答、精炼、报告、近况、考试、验证各是一类，一次只跑一类，只有论文处理的多条线能共占。每一行带进程号和启动时刻，进程没了或被复用就清掉。嵌套的调用不再排队。命令行另有资源闸：按可执行文件哈希和可选的账号组互斥，同一个工具同时只跑一个，总数不超过 9。代价是处理论文时提的问题要等。

模型评分、价格目录和汇率从 3.00 起都不再抓取。设置里原来的外部来源照旧能读、校验、导出导入（`settings/external_sources.py`），旧的设置包能照常打开。

**代码和测试。** `memorive/models/`、`memorive/desktop/settings/`；`tests/test_model_execution.py`、`tests/test_cli_structured_chat.py`、`tests/test_local_openai_compatible_chat.py`、`tests/test_work_log_call_counts.py`、`tests/test_external_sources.py`。

## 8 模型考试

3.00 起页面不再开考，也不显示分数，流程映射里每一步只有「测试模型连接」，用这个服务原来的连接验证。考试代码、题目和以前的成绩留着，服务启动时照旧装好执行器，下面照代码写。

针对流程里的一步，用固定的题考一个模型：抽卡片、核对卡片、分析、读图、向量、重排、异常数据检出。核对分析有考试代码，题包没有发布，现在考不了。榜单分数是通用能力，这里考的是“把这一步做对”。

| 项 | 规则 |
|---|---|
| 分量 | 轻度、半额、全量，20%、50%、100%。抽题先放必考的，再按分层轮流取固定次序的前缀，所以轻度 ⊂ 半额 ⊂ 全量，同一档每次都是同一批题 |
| 答案 | 参考答案从不进请求；程序评分。分析那一步分三组考，三组都完成才有成绩 |
| 修复 | 每类题两次定向修复，修复扣分，因为实际使用时没有人替它改第二次 |
| 冻结 | 计划带哈希，开考时设置变了就不跑；启动有幂等键；同时只有一场，用系统文件锁 |
| 费用 | 开考前给最多调用次数和费用上限；取消在下一次调用前生效，已花的记入 |
| 身份 | 成绩键是（节点、目标配置哈希、执行器）。目标配置含服务、地址、模型名、思考档；本机模型用模型摘要 |
| 留存 | 每次考试一个运行文件夹（计划、逐题、结果）；全量成绩另存一份带时间的记录，只增不改 |

**看模型有没有变差。** 题固定、成绩按时间留着，所以同一个模型隔一段时间再考一次同样的题，分数可以直接比：`start_workflow_exam` 的 `force_exam` 默认开，每次都真的重新跑，不取旧分。例外是分析：三组答完就一直沿用（`_reuse_completed_cohort`），现在不能再考。用得上的地方：

- 服务商悄悄换了版本或降了档：同一档位、同一题量，前后两次差很多。
- 中转站：名字照写，底下换了便宜的模型，[7.2](#72-中转站) 的名字核对看不出来，分数看得出来。可以把官方和中转站各配一个服务，同一步各考一遍；两者的目标配置不同，成绩分开记。
- 命令行工具升级以后。

比的时候：节点、档位、思考程度要一样；模型有随机性，差几分不算，建议考全量，有疑问再考一次。历史成绩在 `model_validation/workflow_exam_scores/`。

**题目从哪来。** 题目、答案、评分规则和图片都是作者合成的，没有用别人的论文，按 MIT 发布，说明在 `release_materials/EXAM_PACKS.md`。异常数据检出的题在源码里（`memorive/exams/assets/data_anomaly/`）。另外六步（读图、向量、抽卡片、核对卡片、重排、分析）的题包只在发布的安装包和便携版里，位置是 `_internal/memorive_model_evaluation/assets`，源码仓库和源码包里没有。从源码打包时给 `build_memorive.py --exam-packs <文件夹>` 才带上，不给就没有这六步的考试；`memorive/exams/resources.py` 先找包里，再找 `source/memorive_model_evaluation/assets`（和 `memorive/` 同在 `source/` 下）。核对分析的考试代码在 `memorive/exams/analysis_reviewer/`，题包没有发布，所以考不了。题目是公开的，模型可能见过，成绩适合和自己以前的比。

**代码和测试。** `memorive/exams/`；`tests/test_exam_tiers.py`、`tests/test_scores.py`、`tests/test_specialized_exams.py`、`tests/test_data_anomaly_exam_cost.py`。

## 9 桌面程序

### 9.1 窗口和页面

一张网页装在系统的 WebView2 里，源码在 `ui/integrated/`（每条路一个文件夹，`shared/` 共用），`tools/build_pages.py` 合成 `bundle_integrated.html`，源和成品不一致构建就停。运行时不取任何外部资源。第一次打开是研究问答，以后回到上次的页面。选网页是为了三种语言、字号、表格和 PDF 预览的排版；代价是接口要写死成名单（[2.2](#22-进程和通道)）。

### 9.2 桌宠和表情包

桌宠是单独的窗口。`memorive/desktop/assistant` 把任务、错误、消息投影成“现在该是哪个表情”，`product/desktop/desk_assistant` 只管绘制。表情包是带 `pack.json` 的文件夹，程序只认写明的场合；图片不参与判断，坏了用自带的。

### 9.3 启动

固定次序：确定程序和资料的位置（`active_place.py`）→ 有没搬完的先搬完 → 取资料的共享锁并核对本程序是登记的版本（`update_startup.py`）→ 开窗口、起服务。一份资料只由登记的那一版打开。

### 9.4 更新

![图 7](figures/d-update.jpg)

*图 7　更新和退回：新版本放在旁边，登记指向哪份就跑哪份；不成就退回去。*

更新索引用 RSA-3072 / SHA-256 签名，逐文件列哈希。取整包，或对着现有版本核过的增量。状态机写进 `updates/`，每一步先记后做：`DOWNLOADING → VERIFIED → APPLYING → READY → WAITING_IDLE → BACKING_UP → BACKED_UP → MIGRATING → MIGRATED → VERIFYING_START → ACTIVATING → COMPLETE`；失败走 `ROLLED_BACK`，判断不了的停在 `RECOVERY_REQUIRED`，由恢复助手处理。新版本装进 `versions/<版本>/app`，`current.json` 指向它；新版本先用编造的资料自检启动通过，才切换；切换后能读真资料才算成功。空间要求：程序盘为新程序加一份资料再加 1 GiB，资料盘为两份资料加 1 GiB。备份和换下来的资料不自动删。

### 9.5 安装、卸载、再装

安装只放程序，资料另一个文件夹。卸载只删程序，列出资料所在的各处。再装时旧的更新记录改名放一边；自己的资料文件夹还没有、上次用的还在，就用那一份，不另开空的。资料身份对不上（损坏、结构版本不同）拒绝打开，不替换成空的。

**向量组件**单独打包（`tools/vector_package.py`）：Chroma、ONNX Runtime、gRPC 从主程序里分出来，放进 `Memorive-vectors`，用户解压到 `Memorive.exe` 旁边。主程序带着这份文件夹每个文件的哈希，启动时全部对得上才加载（`documents/processing/vector_component.py`），因为它含原生库，要和主程序出自同一次构建。没有或对不上时，新任务按关着 02 走，保存的开关、模型和旧索引都不动；研究检索读的 `chunk_vectors.sqlite3` 不经过它，已有的向量照用。文件夹放在版本目录外面，更新和卸载核对程序文件时不受它影响。

帮助的 PDF 不进安装包，网页版和 Markdown 随程序带着，PDF 按钮打开 GitHub 项目页。

### 9.6 任务和消息

处理、精炼、报告、找文献、考试都是任务，在「当前任务」可停可重来。结果记一条消息，红、黄要人确认；消息用稳定定位符（`locator.py`）指向任务、步骤或产物。

**模型未配好。** 收件箱列表每次生成时问一次流程快照：`configuration_ready` 不为真，就把排队中、要走处理流程、还没派发的卡片标 `waiting_for_models`（`documents/inbox/controller.py`）。卡片显示「模型未配好」，自动执行开关旁出一个“!”，自动执行不取这些卡片。已经派发的照它派发时定下的流程跑，不算在内。快照读不出来时照旧显示「已排队」，错误留给派发时报。

**代码和测试。** `memorive/desktop/`、`product/desktop/`、`installer/windows/`；`tests/test_desk_assistant_*.py`、`tests/test_update_startup.py`、`tests/test_updates.py`、`tests/test_private_test_state.py`、`tests/test_data_move*.py`、`tests/test_expressions_at_first_start.py`、`tests/test_packaged_modules.py`。

## 10 公共底座

`memorive/platform` 被所有区引用，自己不引用任何业务区。它回答六个问题：东西放哪、怎么写才不坏、一件事做到哪、谁能同时写、留下什么痕迹、什么不能写进去。

### 10.1 模块

| 模块 | 职责 |
|---|---|
| `folders/policy.py` | 逻辑文件夹 → 路径，依据 `contracts/extensions/DesktopFolderManagementPolicy.json`；论文文件夹和文件的命名 |
| `folders/places.py` | 一个论文任务的文件和产物在哪（`MaterialPlaces`），定位符 |
| `folders/storage.py` | 存储位置的登记簿 |
| `json_files.py`、`jcs.py`、`hashed_payloads.py` | 规范 JSON、RFC 8785、带内容哈希的载荷、整文件写 |
| `jobs/` | 任务的契约、SQLite 库、状态机、开工前检查 |
| `ledger/` | 只追加的账本、文件锁和租约、陈旧锁判定 |
| `logs/`、`progress.py` | 运行日志、长步骤的进度事件 |
| `language/` | 新写的内容用哪种语言 |
| `credentials.py`、`sensitive.py` | 密钥引用、写盘前的敏感检查 |
| `tls.py`、`public_http.py` | 自带根证书、公开元数据的取法 |
| `pdf/` | 唯一的 PDF 读取入口 |
| `windows_paths.py` | 长路径，Windows 账户的真实文件夹 |
| `program_entry.py` | 别的程序启动 Memorive 用的命令 |
| `text_diff.py` | 两份文字的逐行、逐词比较 |
| `pickle_compat.py` | 旧任务里的 pickle 找到类现在的位置 |

### 10.2 资料文件夹的布局

![图 8](figures/d-place.jpg)

*图 8　主盘放程序和资料，论文产物可以在别的盘；更改位置搬的是整个资料文件夹。*

```text
<程序>/  versions/<版本>/app   current.json   updates/   data-moves.json
<资料>/
  .memorive-update.lock            资料的共享锁
  data-owner.json                  这份资料属于哪个安装
  …/profile/
    README.md  AGENTS.md           给人看的说明（界面语言）和给 Agent 的（英文），每次启动重写
    projects/[P-…] 项目名/         一个研究项目：资料、对话和回答、知识、记忆、工作记忆
    library/sessions/[S-…] 标题/   导入的 AI 对话；library/locations.json 是存储位置
    library/card_versions/<哈希>/   一篇论文的卡片版本和条目（3.7）
    global/  ledger/               所有项目共用的记忆；忘掉过什么（无原文）
    index/                         记录在哪个文件的目录，每次启动重做
    inbox/  inbox_source/          留存的原件、登记、暂存批次
    core_jobs/<任务>/              一个论文任务一个文件夹
      core_checkpoint.json         完成到哪个节点
      core_stages/                 节点之间的种子和中间产物
      model_calls/                 本任务的调用；ocr_pages/ 是读过的页
      artifacts/[论文号] 题名/     产物，一篇一夹，平铺，文件名前带 [种类]
    core_jobs/storage.sqlite3      存储位置登记簿
    core_jobs/literature_review.sqlite3   两项核查的状态、报告、意见
    core_runtime/                  sandbox 文档区、ops 日志和缓存、vector-store
    core_task_controls/            本次任务的覆盖和暂停点
    service/business.sqlite3       任务库；端点文件在旁边
    settings/  ui/  model_validation/  task_scheduler/
    workspace/research_workspace/  研究库、研究向量
    workspace/research/            研究运行、以前的研究机会账本、报告时间
    expression_packs/  browser_companion/
```

文件夹只能是策略里列出的，未知的逻辑名报错，路径不能逃出资料根；删除策略是 `NEVER_AUTOMATIC`，整理文件夹时不许动 `SETTINGS` 和 `UI_STATE`。论文号优先用核实过的“姓氏+年份”，核实不了时用 `DOC_` 加来源 SHA-256 前 16 位。**位置只有一处算**，测试会查别处有没有自己拼：

| 问什么 | 谁回答 |
|---|---|
| 程序、资料、便携版的资料在哪 | `product/desktop/active_place.py`（安装器和更新助手用 C# 算同一套） |
| 逻辑文件夹 | `ProfileFolderManager.path_for` |
| 任务文件、产物 | `MaterialPlaces` |
| 研究资料的文件现在在哪 | `memorive/research/workspace/material_files.py` |

**资料就是文件**（`DATA_FILES.md` 定格式，这里不重复）。研究项目、对话和回答、知识、记忆、工作记忆、导入的对话、存储位置、对核查的意见，都以文件为准，数据库是它们的索引。两种文件：只增的 `.jsonl`，一行一条，同一个编号以最后一行为准；一条一个文件的 Markdown，开头每行一个 `键: JSON 值`。文件夹名是 `[种类-四位] 题名`，方括号里是编号哈希的前几位，真编号写在文件里，改名不改文件夹。写的次序是先文件后库：一个事务改到的记录先写文件，写不成整个事务回滚；启动时库落后于文件的补上，文件落后于库的导出，catalog 重做。只有一种重写：忘掉的内容从每一行抹掉，`ledger/redactions.jsonl` 记下编号、时间和原因。设置、任务、运行状态、能重算的东西不进文件。

### 10.3 定位符、存储位置、更改位置

产物在记录里的名字是 `core-artifact:<任务>:<产物下的相对路径>`，不存绝对路径；`product_file` 解析后若跑出产物文件夹就返回空。所以论文搬盘、资料换位置，引用照常打开。

**存储位置**仿照游戏平台的库。登记簿五张表：`locations`（编号、名字、路径、是否移出名单）、`choices`（默认、收件箱选的）、`papers`（该去哪的）、`products`（任务 → 论文、位置、字节数）、`cleanups`（待清的旧位置）。只有服务写，窗口、Agent、卸载页只读；用回滚日志，提交会改文件时间，读的一方凭它决定要不要重读。每个位置放一个写着编号的 `memorive-storage.json`，编号对不上就算离线，**绝不回落到主盘另写一份**。

搬一篇：它的任务都停着且有一个成功 → 逐个复制到 `.moving` 临时名，SHA-256 读回核对 → 登记簿一个事务切换它的全部任务 → 清掉与新位置逐字节相同的旧文件。每个位置至少留 64 MiB。任何一点断电，登记簿指着的那份都是完整的。处理总在主盘做；文件在别的盘时，卡片、向量和研究用的文字仍在主盘，离线也能检索和回答。

**原件只留一份。** 一篇论文的原件在收件箱、工作副本和每个任务的产物里各有一个名字。同一个 NTFS 盘上，它们是同一个文件的硬链接（`documents/storage/files.py` 的 `keep_one`）；建不了链接（别的盘、不支持链接、名字太多）才复制。文件设为只读，因为从任何一个名字存盘都会改到全部。论文的产物在别的位置时，主盘上的收件箱原件、工作副本和页面版式与产物相同，清掉；这篇有任务开始时再取回，不重新转换，也不重复付费（`copies.py`）。已有的多份副本由「存储位置」的「合并重复原件」处理（`storage.merge_originals`，在搬运线程里跑）：逐篇把同一个盘上 SHA-256 等于这篇的副本换成同一文件的链接；有任务在处理的论文跳过，被别的程序打开或所在盘不支持链接的留着，都计数，可以再点一次。论文搬过盘以后，同一个盘上的副本也自动合并一次。

**更改位置**（`product/desktop/data_move/`）搬整个资料：`REQUESTED → COPYING → COPIED → SWITCHING → SWITCHED`，失败走 `UNDOING`。窗口进程自己做，先停服务和 Agent，等所有打开资料的进程退出，独占资料锁。`SWITCHING` 前资料在旧位置，`SWITCHED` 起在新位置；切换要改几份记录，每份整写、可重复执行，下次启动看到 `SWITCHING` 或 `UNDOING` 就接着做完，做不完退回 `COPIED`。新位置的程序 180 秒内没露面可以退回。旧资料改名留着。

### 10.4 写文件和哈希

| 机制 | 用法 |
|---|---|
| `canonical_json_bytes` | 键排序、紧凑、UTF-8，拒绝 NaN 和无穷。设置、快照、考试、IPC 用 |
| `write_json_atomic` | 同文件夹写 `.<uuid>.tmp`，fsync，`os.replace`；读的人见不到半个文件 |
| `jcs.py` | RFC 8785，UTF-16 键序、I-JSON 数值边界；研究和契约记录用，不能换成 `sort_keys=True` |
| `make_hashed_payload` | 载荷自带有类型的内容哈希；编号由身份载荷导出，同样的内容得到同样的编号 |
| SQLite | 写用 `BEGIN IMMEDIATE`；任务库 `synchronous=FULL` + WAL；研究库 WAL、15 秒忙等；读事务不请求写保留 |
| 只增文件 | 调用记录、发送凭证用独占新建（`x`）；考试成绩、工作记忆版本每次一份新的 |

研究库的通用表是 `objects(kind, id, project, body, revision, updated)`，`put(expected=)` 做乐观锁，冲突报 `REVISION_CONFLICT`；另有只增的 `events` 和片段表 `chunks`。公开事件只记种类、状态、修订号，不记正文；临时对话的资料不写事件。

### 10.5 任务库和状态机

`DurableJobStore` 五张表：`jobs`（整份 JSON 加版本号）、`events`（全局连续序号）、`idempotency`（命名空间 + 键 → 载荷哈希和结果）、`outbox`（外部效果 `PENDING → IN_FLIGHT → SUCCEEDED / FAILED`）、`metadata`。

- **幂等**：同一个键再来，载荷哈希相同就返回第一次的结果，不同报 `IdempotencyConflict`。
- **乐观锁**：改任务要带 `expected_version`，不符报 `VersionConflict`。
- **事件与任务同一个事务**，序号必须连续；`integrity_report` 查 SQLite 完整性、序号连续、行与载荷一致。
- **写不进密钥**：字段名像 `api_key`、`password`、`token`、`secret` 的载荷直接拒收。

![图 9](figures/d-states.jpg)

*图 9　任务的状态。绿色是完成，赭色是停和恢复；全部转换在下表，表里没有的一律拒绝。*

| 从 | 可以到 |
|---|---|
| `CREATED` | `PREFLIGHT` |
| `PREFLIGHT` | `QUEUED`、`BLOCKED_BEFORE_START` |
| `QUEUED` | `RUNNING`、`CANCEL_REQUESTED` |
| `RUNNING` | `PAUSE_REQUESTED`、`CANCEL_REQUESTED`、`RECOVERY_REQUIRED`、`SUCCEEDED`、`FAILED` |
| `PAUSE_REQUESTED` | `PAUSED`、`CANCEL_REQUESTED`、`FAILED` |
| `PAUSED` | `RESUME_REQUESTED`、`CANCEL_REQUESTED` |
| `RESUME_REQUESTED` | `RUNNING`、`RECOVERY_REQUIRED`、`FAILED` |
| `CANCEL_REQUESTED` | `CANCELLED`、`FAILED` |
| `RECOVERY_REQUIRED` → `RECOVERING` | `RUNNING`、`PAUSED`、`FAILED` |

`PREFLIGHT` 对着能力快照查：每项能力是必需还是可选、在不在、够不够格，缺必需的就停在开工前，不花钱。

一个停下的任务文件夹怎么判（`recovery_classification`），次序就是优先级：事件序号断了 → `CORRUPT_EVENT_LOG`；没有租约或已释放 → 不用恢复；租约是别的电脑写的、进程身份查不清 → `BLOCKED_IDENTITY_UNKNOWN`；同一进程还活着 → `ACTIVE_WRITER_PRESENT`；租约没到期 → 等；账本前缀哈希和租约记的不同 → `BLOCKED_METADATA_DRIFT`；都排除了才是 `RECOVERABLE_STALE`。

### 10.6 断点续跑

**检查点**是 `core_checkpoint.json` 里一个节点前缀：只能按拓扑次序加一个，读到的不是前缀就报 `Core_CHECKPOINT_NON_PREFIX`。节点先写产物、验证、登记绑定，最后才推进检查点；所以崩在中间只会重做这一个节点。

**重新处理**不改旧任务，建一个后继任务：从旧任务抄过来前缀需要的种子，每一份抄前抄后都对哈希。

| 从哪一步重来 | 抄什么 |
|---|---|
| 01 | 读过的页（来源、图、提示词、模型四样都同才用） |
| 04 | `03_card_seed` 和它的绑定 |
| 05 | 04 的核对收据和那张卡（不再付一次核对） |
| 06 | `05_admitted_card` |
| 07 以后 | `06_context_pack`，再往后 `07_analysis`、`08_judgment` |

**向量**先整篇算完再写，写之前记持久检查点；Chroma 打不开时整库挪开，从 `chunk_vectors.sqlite3` 和段重建。**模型调用**不重复付费：`pre` 落盘失败就不发；发了没有 `post` 的视为“可能已付费”，云端的停在 `UNCERTAIN` 等人点，本机的算失败可直接重来。

暂停和取消是协作式的：节点之间和每次模型调用前问一次 `execution_checkpoint`；正在跑的本机生成可以中断，云端的等它回来。

### 10.7 多进程和锁

窗口、服务、每个 Agent、每个插件都是独立进程，同时开着同一份资料。

| 资源 | 机制 | 冲突时 |
|---|---|---|
| 资料整体 | `.memorive-update.lock` 共享读句柄，各进程一直拿着；更新、更改位置要独占 | 独占拿不到就等或放弃；拿着独占时新进程报 `UPDATE_MAINTENANCE_IN_PROGRESS` |
| 一份资料一个窗口 | `desktop.instance.lock` + 激活队列 | 第二次启动把目标写进队列后退出 |
| 一个文件一个写者 | 字节锁 `KernelFileLock`，非阻塞；账本另加租约（主机、进程号、启动时刻、心跳、账本前缀哈希） | `ConcurrentWriterError` |
| 日志追加和清理 | `<log>.lock` 首字节锁，跨进程 | 等 |
| 研究库、任务库 | SQLite + 乐观版本 | `REVISION_CONFLICT`、`VersionConflict` |
| 模型额度 | `categories.sqlite3`、`cli_resources.sqlite3` 的排队行 | 排队 |
| 考试 | `worker.lock` | `WORKFLOW_EXAM_ALREADY_RUNNING` |

进程身份用“进程号 + 启动时刻”，进程号被复用能认出来；同名主机靠主机哈希区分，共享盘上别人的租约不会被误清。

### 10.8 日志、进度、诊断

**运行日志** `log.txt` 一行一个 JSON：时间、模块、事件、级别（`progress` 给人，`detail` 给排错的 AI）、类型（`event`、`accounting`、`reason`）。写口只有一个 `_append`，以追加模式打开；写完发现文件变短报 `AppendOnlyViolation`。错误必须带 `step` 和 `error`。账目八个字段，供总账汇总；原因记录限五类：核验、抽查、回滚、生命周期、执行模式切换。清理按 7、30、90 天，只删事件和原因，账目和读不出时间的行留着；服务每次启动的输出文件、窗口启动日志一并清。

**进度** 是有界的旁路观察，出错不影响业务：任务开会话，节点按固定的阶段和单位报（页、段、条、轮、行……），计划哈希、总数不许中途变，完成数只增。窗口从任务记录读回来。

**诊断包**去掉密钥和个人路径，仍含禁止内容就拒绝生成。

### 10.9 语言

`freeze()` 在任务排队前定下输出语言，随任务走。卡片、分析、核查报告一律用来源语言；其余是：显式参数 > 当前这句里完整的祈使（“用英文回答”，引号、代码、引用块里的不算，互相矛盾的不算）> 界面语言。结果是一份可校验的记录，含决策方式、设置修订号和给模型的固定指令。原文、题名、引文、数字、单位、DOI、证据编号从不翻译。非中文来源的产物里若混进模型或模板加的汉字，写盘前拒绝，原文本来就有的除外。

### 10.10 密钥和敏感内容

密钥在 Windows 凭据管理器，设置只存 `REF:windows:<名字>`；解析只在发请求前一刻，用完就清掉。`scan_sensitive` 在设置、快照、结果写盘前递归检查：键名像密钥、值像 `sk-…`、GitHub 令牌、私钥块，一律抛错，不打码了事。导出的设置、诊断包、日志、收据都不含密钥。

### 10.11 网络

公开元数据（书目）走 `public_http`，不带凭据，地址固定，用系统自带的 `curl.exe` 和用户选的代理。根证书是随包的 Mozilla 集（按 SHA-256 钉死，构建时核对）加系统证书，从不装进系统。Agent、插件通道不联网；引用链接只在 `127.0.0.1` 上等本机的点击。

### 10.12 打开 PDF

`open_pdf(路径或字节)` 是只读 PDF 的唯一入口：页数、元数据、XMP、文字、行、块及坐标、页框、出图。返回的都是普通数据，PDFium 的对象不出这个文件夹，库可以整个换掉。PDFium 不是线程安全的，锁只包一次操作，等模型看图时不占着。要口令的只给 `locked`，读取即报错。字形判定见 [3.2](#32-转换清理切段向量)，表在 `glyphs.py`、`old_font_tables.py`，不按题名、数值或页坐标匹配。

**代码和测试。** `memorive/platform/`；`tests/test_material_places.py`、`tests/test_storage_locations.py`、`tests/test_storage_moves.py`、`tests/test_data_move*.py`、`tests/test_jobs.py`、`tests/modules/run_ledger/`、`tests/modules/runtime_log/`、`tests/test_pdf_reading.py`、`tests/modules/document_processing/test_pdfium_glyphs.py`。

## 11 给 Agent 用

方向（2026 年 11 月）：做 Agent 工具的长期记忆库和知识补充库。对 Agent 的三条承诺：引用打得开原文；写下的看得出是谁、凭什么；改错的改得回来。

![图 10](figures/d-agent.jpg)

*图 10　两个方向：Agent 来查资料、互相接着做事；还有从研究问答把事交出去。*

### 11.1 通道

| 通道 | 谁发起 | 命令 | 授权 |
|---|---|---|---|
| 接入（MCP） | Agent | `Memorive.exe --memo-agent --client <编号> --mcp` | 按接入 |
| 单次调用 | 脚本、SDK | 同上，`--call <方法>`，参数走标准输入 | 按接入 |
| 完整权限 | Agent | 不带 `--client` | 不限项目，检索按软件设置可用模型 |
| 插件 | Obsidian、Zotero | `--connector-serve` | 按连接（[第 12 章](#12-和外面怎么连)） |
| 交给 Agent | 研究问答 | 命令行 Agent 走[第 7 章](#7-模型怎么调用)的出口；桌面应用走文件夹 | 按对话 |

没有密钥，接入本身不开端口：同一台电脑同一个用户之间用不着网络。信任边界在 `memo.capabilities` 里写作 `local_same_os_user`：授权是策略，挡不住同一用户下能直接读资料文件夹的程序。

写法里只有程序和编号，没有资料的位置：打包版自己找当前资料（`own_workspace`），旧写法里的路径按搬移记录换算（`workspace_now`）。程序的路径用安装时放的固定入口，更新换版本不用改写法。三种格式（TOML、JSON、YAML）是同一条命令，每种都由测试用对应的读取器读回来。

**接上和断开**（`agent_connect.py`）。设置页「Agent 接入」的开关、`--agent-connect <编号>` 走同一段代码：开一个接入，把 Memorive 加进 Agent 的 MCP 服务器，装上 Skill；任何一步不成就退回关。有命令行的用它自己的 `mcp add`；没有的改它的配置文件，改前备份，只动 memorive 一项，改完按原格式读回来，读出来不对就不写。认得命令行，也认得 Codex、Claude、DeepSeek Harness、Antigravity 的桌面版；Claude Desktop 单列一行，没有 Skills 文件夹，不装 Skill。

**接没接通看宿主**（`client_receipts.py`）。开关开着只说明配置写好了。Agent 启动 Memorive 以后，服务端替这个接入查一次能做什么，再打开一段它读得到的原文，结果存成回执；圆点照回执显示（等待、没有材料、读到证据、没有权限、没能打开）。关掉再打开，从那一刻重新算。

### 11.2 协议

换行分隔的 JSON-RPC 2.0，UTF-8，一行至多 4 MiB。协议版本认 `2024-11-05`、`2025-03-26`、`2025-06-18`、`2025-11-25`，别的按最新回。`initialize` 没完成就调用报 `INITIALIZE_FIRST`。工具名把 `memo.search` 写成 `memo_search`；每个工具带 JSON schema（`additionalProperties: false`）、只读、破坏性、开放世界三个标记。有工作记忆权限时，`initialize` 的说明里多一段何时用它。第一次用先调 `memo.capabilities`：带 `view: start` 给一份短指南和能看到的项目；不带参数给完整的方法、权限、缺什么和去哪里开，以及用户选的回答风格（`answer_style`，每次现读）。给 Agent 的完整指南随程序附带，是 `integrations/developer/MEMORIVE_AGENT.md`。

业务错误走工具结果的 `isError`，协议错误走 JSON-RPC `error`，都只给代码，不给可能带路径或正文的消息；单次调用的退出码 0、1、2、130。进程随 Agent 起停，持有资料的共享锁；更新和更改位置要等它退出。

### 11.3 授权

接入记录 `developer_client`：名字、是哪个 Agent、是否启用、项目（`["*"]` 是全部，或至多 100 个）、连接、权限、Zotero 私注的授权。权限十项，按方法查：

| 权限 | 方法 |
|---|---|
| `read` | `projects`、`connections`、`search`、`read_evidence`、`paper_search`、`card_entries`、`read_card_entry`、`read_entry_evidence`、`check_sentence`、`paper_notes`、`judgment_history`、`search_preferences`、`search_preferences_preview`、`prepare_tension`、`skill_context`、`outputs`、`job_status`、`job_lookup`；`capabilities` 不要权限 |
| `events` | `events` |
| `work` | `work_list`、`work_resume`、`work_update`、`work_search` |
| `draft` | `submit_draft`、`skill_answer`、`card_draft_submit`、`card_draft_status` |
| `import` | `import_preview`、`import_commit` |
| `export` / `writeback` | `export` / `writeback_prepare`、`writeback_ack` |
| `automation`（提交还要 `model`） | `job_submit`、`job_cancel` |
| `preferences` | `search_preferences_apply`、`search_preferences_undo` |

![图 11](figures/d-call.jpg)

*图 11　一次调用要过的几道检查。哪一道不过，就停在那里，回一个代码。*

每次调用现查，次序固定：参数 schema → 接入存在且启用（`CLIENT_DISABLED_OR_UNKNOWN`）→ 权限（`CLIENT_SCOPE_DENIED:<权限>`）→ 项目（`CLIENT_PROJECT_DENIED`）→ 连接，连接的项目也要在名单里（`CLIENT_CONNECTION_DENIED`）→ 临时对话的资料一律当不存在。关掉接入立刻生效，不用改 Agent 的配置；被关的 Agent 再连只看到一个工具，说明去哪里打开。

提交任务另要两道：全局的「允许自动化提交任务」（默认开，队列 1–100，默认 20），和接入的 `model` 权限；任务记下当时的授权修订号，执行前再核，变了就不跑（`CLIENT_GRANT_CHANGED`）。一个接入只能查、取消自己提交的任务。

**任务续接**（`task_progress.py`）。`job_status` 给出任务在哪一步（等桌面打开、排队、运行、在哪一步失败、卡片已存登记待补……）和接下来能做什么。没收到提交的回音，用同一个 `request_id` 调 `job_lookup`：收下了给任务，拒绝过给拒绝的代码，什么都没留下就说不知道，同一个请求再发一次也只收一次。桌面重启后，正在移交的处理任务重新排队；提问和重跑失败的步骤不自动再来，因为会再调用模型。

没有 `model` 权限时的 `memo.search`：不调用任何模型（本机的也不用）、不等书目服务、问题不发给任何向量服务。有 `model` 权限时照项目的检索设置走，开了向量或语义打分的会用到那个模型。`memo.paper_search` 和读卡片、读原文始终只在本机。

**Zotero 私注**（`private_notes.py`）。高亮、评论和子笔记按来源认，不按内容猜。授权单独存，按 Zotero 连接给，分 `read` 和 `model` 两项，全部项目的授权不包含它。没有授权的接入什么都看不到：没有命中、没有计数，拿着以前的编号也读不到，依据它们得出的知识也不给。关掉授权会留下记录，Agent 再读时得到 `PRIVATE_NOTES_REVOKED`。

预设四个，新接入默认第一个：

| 预设 | 权限 |
|---|---|
| 制卡 `cards` | `read`、`events`、`import`、`automation`、`model` |
| 只读 `read` | `read`、`events` |
| 接着做 `continue` | `read`、`events`、`work` |
| 交草稿 `draft` | `read`、`events`、`draft` |

以前版本建的接入保持原来的权限。开发者模式把对话、Agent、接入、自动化当一份文档改（`research_settings.py`）：带各部分的修订号，先全部检查，再一个事务写，任一处不合格就什么都不写。「Agent 接入」的开发者模式只改全部接入和自动化，删掉的接入保存时删除。

### 11.4 查资料

| 方法 | 参数 | 要点 |
|---|---|---|
| `memo.projects` | 无 | 只列授权的 |
| `memo.search` | `project`、`query`、`limit`（默认 8，至多 24）、`artifact_ids` | 与研究问答同一个排序器（[4.3](#43-检索)） |
| `memo.read_evidence` | `evidence_id`、`project`、`expected_hash` | 重读一段，逐项核文件没变；哈希不符报 `EVIDENCE_VERSION_CONFLICT` |
| `memo.paper_search` | `project`、`query`、`paper_limit`、`excerpts_per_paper` | 按论文给：卡片、命中的层、每篇几段；每段带一条能直接打开它的调用 |
| `memo.card_entries`、`memo.read_card_entry` | `project`、`paper_id`，再加 `card_version_id`、`entry_id` | 项目收着的那一版卡片的条目（[3.7](#37-卡片版本条目和旁边的取舍)），原样给值、可信程度和锚点 |
| `memo.read_entry_evidence` | 同上，加 `anchor_id` | 回到项目里的原文找这条引文：页、表、行、列、表题里的条件；`original_read` 说这次读没读到原文 |
| `memo.check_sentence` | `sentence`、所引的片段或 `paper_id` | 句子里每个数字在原文哪一格，和句子点名的行、列、表对不对得上 |
| `memo.judgment_history` | `project`、`entry_id` | 一条知识各版的理由和人的决定（[4.7](#47-知识)） |
| `memo.paper_notes` | `project`、`paper_id` 或 `query` | Zotero 私注，要单独授权 |
| `memo.prepare_tension` | 至少两篇的片段 | 只排出要比的维度，不作判断 |
| `memo.events` | `cursor`、`limit`（至多 200） | 授权项目里的变化，游标超前报错 |

一条结果带：正文、题名、页或行、`content_hash` 和片段哈希、资料层（原文、清理、卡片、分析、确认的知识、笔记、批注）、在源应用里打开的链接、版面位置、知识的准入状态，以及文件在本机的位置（能读文件的 Agent 靠它打开原件，代价是带出 Windows 用户名）。读卡片和条目的几个方法不给本机路径。

`read_evidence` 的结果另带 `desktop_url`，是 `http://127.0.0.1:<端口>/evidence?…`，写着片段编号、项目和哈希。Agent 把它放在页码上，点开时桌面窗口核过哈希才显示那一段；窗口没开，由打包版的监听进程先打开窗口（[2.2](#22-进程和通道)）。

**核对一句话**（`sentence_check.py`）只比字面：先读句子所引的片段，再读项目里这篇的正文。一个数字有几处时，依次按所引片段、点名的行、点名的列、别的表题里的条件收窄，收不到一处就全部列为候选。哪张表里都没有时，看是不是两格之差。同一段代码给 Agent 和两个插件用。

重读单独成一个工具，因为数字写进稿子之前该看的是原文，不是检索时的记忆。按论文查和读原文不用模型，因为 Agent 查资料是随问随查，要快、不外发；按词找加上让 Agent 自己把词换成英文够用。

### 11.5 写回的五种

| 写什么 | 落成什么 | 谁确认 |
|---|---|---|
| 知识草稿 | `review_pending` 的草稿，1–24 个片段，可带理由 | 人 |
| 卡片（`card_draft_submit`） | 论文的一个卡片版本，未核、不是当前的一版（[3.7](#37-卡片版本条目和旁边的取舍)） | 人采用 |
| 研究回答（`skill_answer`） | 对话里的一份新回答 | 人采纳 |
| 导入 | 预览 → 按预览哈希提交，文件变了要重新预览 | 授权即可 |
| 笔记写回 | 先给整份文本，宿主写完再回执哈希 | 授权即可，只动自己那一段 |

没有一种能批准知识或改动当前的卡片。处理论文走任务（[11.3](#113-授权)），卡片照[第 3 章](#3-一篇论文怎么处理)的流程做。

**第一张卡**（`desktop/settings/first_card.py`）。生成卡片这一步还没有模型时，Agent 征得用户同意后可以在本机运行 `Memorive.exe --memo-agent --setup-card-cli`：登记已登录的 Codex 里的 `gpt-5.6-luna`，验证通过才绑给 03；已经有模型的不动。没设过核对模型的，04 关掉。设好以后发一条蓝色消息，写明用了哪个模型、04 关了没有；设置页停在用户原来的模式。

### 11.6 项目工作记忆（测试版）

一个 Agent 留下做到哪、怀疑什么、人定了什么，另一个 Agent、另一天接着做。四个方法，另起一项权限，不调用模型；窗口、研究问答和它的记忆都碰不到它，反过来也一样。

| 对象 | 字段 | 编号 |
|---|---|---|
| `work`（`MemoWork-v1`） | 名字 ≤160、状态 `active / paused / done`、下一步 ≤1000 | `work_` + 12 位 |
| `work_record`（`MemoWorkRecord-v1`） | 种类、正文 ≤4000、出处 ≤2000、片段 ≤24、约定的适用 | `<work>-r<序号>` |
| `work_version`（`MemoWorkVersion-v1`） | 前两者每次保存的内容、作者、时间 | `<编号>-v<版本>`，写后不改 |

记录六种：`progress`、`assessment`、`decision`、`discussion`、`convention`、`lesson`。`convention` 必须带 `applies`：`conversation`、`action`（要写明是哪件事之前）、`always`。作者由程序填成接入，Agent 填不了。片段引用存编号、题名、页行和 `content_hash`，以后可以按哈希重读。

- **列**（`work_list`）：默认 `active`、`paused`，`done` 只给个数；按状态、首写时间排。
- **接**（`work_resume`）：记录按首写次序，从最新往前装，到 16,000 字为止（以 Agent 一次收约 25,000 token 估），更早的用 `before` 翻；另给 `conversation` 和 `always` 约定。`action` 约定不倒出来，只给一句“合并、推送、删除、发布之前来查”。`versions_of` 看一条的全部历史。
- **写**（`work_update`）：一次最多 20 条，全写或全不写；改已有的带读到的 `version`，不符报 `WORK_VERSION_CONFLICT`、`RECORD_VERSION_CONFLICT`；内容没变不算新版本。
- **找**（`work_search`）：[4.3](#43-检索) 的分词和 BM25；命中词不到问题词的十分之一的丢掉，长问题碰巧同一个词不算；同分按首写次序。`before_action` 给出全部 `action` 约定，按相关度排，不截断。

| 会出的错 | 规则 |
|---|---|
| 把猜的写成定的 | 作者由程序填；决定、讨论、约定要有人的原话作出处 |
| 把对的改错 | 旧版全留，可比可回 |
| 说得多的被当成重要 | 次序只按首写时间，读、改、提及都不前移 |
| 上下文被几个月的记录塞满 | 按一件工作给，有页长 |
| 待确认堆着没人看 | 不设确认队列，但从不写“已确认”；确认过的结论在知识里 |
| 约定每次都念，最后没人看 | 分三种时机，动手前的到那时才给 |

还没有：给人看和改的页面，删除。所以标测试版，并提醒不要写密钥。

### 11.7 交给 Agent

**包**（`MemoAgentHandoff-v3`）：问题、对话、至多 24 个片段、语言记录、风格偏好，和一份绑定：对话修订、所选路径的哈希、研究主题快照、每份资料的内容哈希、记忆的修订。绑定整体取哈希；交出、打开、交回时各核一次，任何一项变了报 `HANDOFF_VERSION_CHANGED`。对话里引用已失效的消息不带。

**命令行 Agent** 在后台跑一个回答任务，走[第 7 章](#7-模型怎么调用)的出口和[第 4 章](#4-一个问题怎么回答)的核对。**桌面应用** 得到一个文件夹：`handoff.json`、`transport.json`（怎么调回来）、`sources.md`、`materials/`（原件、提取的文字，一段一个片段编号）、`conversation*.md`（每个约 8 万字）、`START_HERE.md`、四处各一份 Skill（`.claude`、`.agents`、`.dsh`、`.codebuddy` 的 `skills`），以及列着每个文件哈希的 `manifest.json`。备包不发送、不调用模型；提示词放剪贴板，由人粘贴发送。回答风格写的是备包那一刻的；接入没有私注授权的，包里不带 Zotero 私注。

**交回**（`memo.skill_answer`）在一个事务里查完才写：绑定有效；对话没有在跑的任务；请求编号幂等，重复的返回原收据，内容不同报 `IDEMPOTENCY_CONFLICT`；`coverage` 必须恰好覆盖交出的每份资料，`partial / unread` 要写缺口；每条 `claim` 的文字要在回答里，`source_statement` 和 `inference` 必须有支持；每个支持按 `content_hash` 重读片段，引文逐字（空白归一）出现；正文里的 `[n]` 不越界。通过后成为对话的一份新回答，标 `semantic_support: NOT_ASSESSED`：程序核了出处，没有替人判断对错。

### 11.8 memo-research

随程序附带的 Skill，三条命令：`find` 按词在交接的资料里列编号段落，`read` 全部留下，`answer --return` 检查草稿并交回。草稿每句后写 `[E3: "逐字引文"]`，引文要含句中每个数字；推算写 `[inference E3: …]`；常识不带标记也不带数字。资料里没有的不从记忆补，`answer` 会拒绝没有段落报告过的值。

没有 Python 时有两条路：`Memorive.exe --memo-bridge`（用自带的 Python），或 Skill 自带的 C 程序 `memo_bridge.exe`。能装进 8 种 Agent 的 skills 文件夹（`skill_install.py`）：在「Agent 接入」打开一个 Agent 的开关时装上，关掉时移到备份（`agent_connect.py`）；以“家目录存在”判断装没装那个 Agent，用整夹哈希判断版本，替换前把旧的移到备份，不打开开关就不装不更新。

### 11.9 脚本接口

接口版本 `1.9.0`，`1.0.0` 起的方法照旧可用；schema 在 `integrations/developer/api-v1.schema.json`，带 Python、JavaScript 客户端和例子。和 MCP 是同一组方法、同一套授权；任务提交的 `request_id` 幂等，格式 8–96 个词字符或连字符。

### 11.10 还没有的

工作记忆的查看、修改和删除页面；按语义找工作记录；把会话管理里的一句原话直接作记录的出处；确认过的知识和工作记录互引；没走过的 Agent、WSL 里的 Agent、不装桌面程序单独用。什么时候做、做成什么样没有定。

**代码和测试。** `memorive/research/workspace/` 的 `developer_api.py`、`developer_protocol.py`、`agent_protocol.py`、`agent_entry.py`、`agent_forms.py`、`agent_connect.py`、`work_memory.py`、`handoffs.py`、`agents.py`、`skill_bridge.py`、`skill_contract.py`、`skill_install.py`、`research_settings.py`；`paper_reading.py`、`entry_evidence.py`、`sentence_check.py`、`private_notes.py`、`task_progress.py`、`client_receipts.py`、`evidence_links.py`；`integrations/skills/memo-research/`；`tests/test_agent_workspace.py`、`tests/test_agent_connect.py`、`tests/test_developer_access.py`、`tests/test_card_entry_access.py`、`tests/test_sentence_check.py`、`tests/test_private_notes.py`、`tests/test_task_resume.py`、`tests/test_client_receipts.py`、`tests/test_research_settings.py`、`tests/test_work_memory.py`、`tests/test_memo_research_skill.py`、`tests/test_skill_install.py`。

## 12 和外面怎么连

### 12.1 Obsidian 和 Zotero 插件

插件启动 `Memorive.exe --memo-agent --connector-serve`，逐行 JSON，一行至多 8 MiB，20 秒没有调用就退出，免得挡住更新和更改位置。每次带连接编号，它提到的预览、任务、动作、对话都要属于那个连接；临时对话不给。一次 `connector.view` 回答一块面板要的全部，长字段省去，没变的部分只回时间戳。

加入分两步：`preview` 列新增、改过、没变、加不了和原因，`commit` 按预览哈希建索引，可断点续跑。一篇论文的文件、书目、批注、笔记是分开的资料，带种类；单文件至多 24 MB，`.pdf`、`.md`、`.txt`。加过的改了，插件通知重读；删了就搜不到。检索只在本机。

**一次处理多篇**（`batch_processing.py`，在「连接与同步」里）分预览和提交。预览只读：每篇是沿用已有的卡、正在做、缺条件还是可以做，每一步的模型在哪里。提交带着预览的哈希，流程或模型变了就拒绝（`BATCH_PLAN_CHANGED`）；只排勾上的、现在仍能做的，同一次提交再来一遍不会多排。一次最多 200 篇。

面板里的「核对数值」就是 [11.4](#114-查资料) 的核对一句话；知识草稿只带选中那几句所引的来源，并记着取自哪个回答的哪一版。

写回只换 Memorive 自己那段：Markdown 用标记围住；Zotero 的编辑器会吃注释，改用一行正文分界。人改过那段就另存一份。插件没有网络和密钥，能做错的最坏的事是写坏用户的笔记、拿走不该给的内容，规则对着这两样定。

**原件留在 Zotero、Obsidian。** 从插件加进来的 PDF 带一条 `held_elsewhere`：哪个程序、条目、路径、SHA-256、大小（`documents/storage/external.py`）。收件箱照常拿一份处理；成功以后这份和产物里的 `[PDF]` 去掉，原件就是那个程序里的文件，文字、卡片和分析照旧在 Memorive。资料库和收件箱预览按记录看原件，三种状态：在；不在（「原件丢失」，只剩存下的文字）；指纹对不上（「来源变化」，要不要重新处理由人定）。Zotero 的附件改名或挪动后按条目再找一次（定位由 `desktop_connections.py` 给），Obsidian 的只认路径。Zotero 的附件重新处理时，新的一版另成一篇，旧的那篇和卡片留着。

**代码和测试。** `connections.py`、`batch_processing.py`、`companion.py`、`connected_notes.py`、`companion_setup.py`、`integrations/`；`tests/test_batch_processing.py`、`tests/test_companion.py`、`tests/test_companion_plugins.py`、`tests/test_companion_setup.py`。

### 12.2 浏览器插件

录制见 [6.2](#62-录制)。录下的 JSON 先存浏览器下载文件夹，桌面端按身份回执认领、导入、移走。页面标记名借用了 AI Chat Exporter（Covai Labs，AGPL-3.0）和 AiMsgExport（QingJ，MIT）整理过的事实信息，没有复制代码。

**代码和测试。** `memorive/sessions/companion/`；`tests/test_browser_capture_*.py`。

## 13 边界

### 13.1 出站

哪一步把什么发给谁，见[使用指南 11.3](manual.md#113-隐私什么会发给谁)。设计上的保证：每次出站都有记录（给谁、哪个模型、多少字节，无正文）；本机模型只到 `127.0.0.1` / `::1`；本机检索不发、不查 DOI、不云端排序；精炼先遮蔽敏感内容；错误信息也遮蔽。

### 13.2 备份和恢复

没有定期备份。退出后复制资料文件夹和每个存储位置就是备份，放回去就是恢复；密钥不在里面。能这样做，是因为资料自足、位置一处算、产物用定位符、登记各在自己的库里。开着复制会缺锁文件旁的几份，恢复后服务可能拒绝启动。

从旧版升级后第一次导出前，研究库用 `VACUUM INTO` 整库留一份 `research_workspace_v1.before-files.sqlite3`，以后不再写；重建时坏的库改名 `research_workspace_v1.damaged-<数字>.sqlite3` 留着。忘掉内容的事务把这些留着的库里同一条也改成事务后的样子再压缩；打不开的那份每次启动报告，由用户删。

### 13.3 已知的限制

- 只有 Windows 10 22H2 和 Windows 11，安装包没有代码签名。
- 识别、回答、引用都会错，重要数字回原文。
- 中文回答对英文原文不能逐字核对，只核数字和单位，有一个对不上就是“需复核”。
- 长论文分段看，跨段联系靠另一轮比较，可能漏。
- 中转站换了模型而照写名字，程序看不出来。
- 升级到 3.00 只用 v2.00 处理过的 4 篇真实论文试过，没试过更大的资料库。
- v2.x 的卡片，研究问题、主要发现、结论、研究对象、比较项和一部分方法的锚点没有引文，`memo.read_entry_evidence` 对它们返回 `no_quote`。重新制卡后才有。
- 更新每次多占一份资料的地方，要人自己清。
- Agent 侧：工作记录没有给人看的页面，按字面找；核对一句话只比字面，「Table 2」单独占一行、标题写在下一行的表题读不到。
- 比较项的条件核对认不出：条件只写在正文里，表没有编号，卡片和表题叫法不同。没有标记的，重要的数字照样对照原文。

## 附录 A　数据来源和许可

| 内容 | 来源 |
|---|---|
| 书目和元数据 | Crossref、OpenAlex、arXiv 的公开接口 |
| PDF 渲染和取字 | PDFium、pypdfium2（BSD-3-Clause / Apache-2.0） |
| 文档转换 | markitdown、Marker（可选，另装）、自己写的 PDFium 版面代码 |
| 界面里的 PDF 预览 | PDF.js（Apache-2.0） |

主程序从 v2.00 起是 MIT 许可；桌宠、表情和角色图像不在代码许可里，见 `ASSET_NOTICE.md`。Memorive-PDF 是单独的程序，AGPL-3.0-only。完整的第三方许可见 `THIRD_PARTY_NOTICES.md`。

## 附录 B　术语对照

| 界面上的叫法 | 代码里的名字 | 在哪 |
|---|---|---|
| 01–09、数据分析、逻辑分析 | `01_DOCUMENT_INGEST` … `09_HUMAN_FINAL`、`E2_DATA_REVIEW`、`E2_LOGIC_REVIEW` | `documents/workflow/contracts.py` |
| 原始转换文档、清洗文档 | RawMD、CleanMD | `document_convert_convert.py`、`document_clean_clean.py` |
| 段 / 片段 | chunk / excerpt（`evidence_id`） | `documents/processing` / `research/workspace/evidence.py` |
| 卡片条目、卡片版本 | entry、card version | `documents/card_distillation/entries.py`、`documents/library/card_versions.py` |
| 取舍 | entry note | `research/workspace/entry_notes.py` |
| 知识草稿 | feedback | `research/knowledge_feedback` |
| 接入 | developer client | `developer_api.py` |
| 工作、工作记录 | work、work_record | `work_memory.py` |
| 连接 | connection | `connections.py` |
| 存储位置 | location | `platform/folders/storage.py` |
| 可信程度 | `verified`、`anchor_uncertain`、`flagged`、`unknown` | `card_review/grading.py` |
| 流程映射 | workflow mapping | `desktop/settings` |
