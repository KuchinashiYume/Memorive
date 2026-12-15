# Memorive Design Document

v3.00 · December 2026

This document is for developers who need to understand, modify, or review the codebase. For usage, see the user guide. For files to change and tests to run, see [DEVELOPING.md](https://github.com/KuchinashiYume/Memorive/blob/main/memorive_desktop/DEVELOPING.md) in the source tree. Paths are relative to `memorive_desktop/`. `memorive/` refers to `source/memorive/`.

## 1 Goals and Constraints

| Goal | Implementation |
|---|---|
| Traceability | Card field → `chunk_id` → page. Answer → `evidence_id` plus content hash. Card entry → `card_version_id` plus `entry_id`, so an earlier version still opens after a new card. A hash mismatch anywhere in the chain fails the read. No fallback display. |
| Growth | Human-confirmed conclusions enter the same index as derived material linked to parent excerpts. A derived item becomes invalid when a parent excerpt does. |
| Agent use | MCP over stdio, authorized per access entry. Search material, read card entries, make cards, submit drafts, and use project work memory ([Chapter 11](#11-agent-integration)). This became the primary direction in November 2026. |

Constraints throughout the system:

1. **State stays local.** Outbound requests are limited to the steps in [Chapter 13](#13-boundaries) (see the table in [User Guide 11.3](manual.md#113-privacy-what-is-sent-and-to-whom)). The model selected by the user determines the destination at each step.
2. **Originals are read-only. Outputs are append-only.** Processing never overwrites the previous step's output. Reprocessing creates a new task.
3. **Citation closure.** The answer's `citations` are restricted by the JSON Schema `enum` to the excerpt IDs supplied for this request. References outside that set invalidate the entire answer.
4. **Numeric closure.** Every key number in a Card carries a quote from the paper, and the number must be in that quote. If no material is available, drop any sentence of an answer containing a number in its entirety.
5. **Human approval.** Knowledge, refinements, and final Card reviews wait for confirmation. Agent work records are an exception. They are available immediately and count only as statements by a particular Agent.
6. **Record the version and author of every change.** Applies to answers, refinements, knowledge, and work records.
7. **Persist before sending.** Write and fsync a `pre` record before calling the model. Write the `post` record when it returns. Records contain no body text, request headers, or keys.

Cost: extra disk space, an extra confirmation step, and a preference for returning "not found."

## 2 Overview

### 2.1 The Loop

![Figure 1](figures/d-loop.jpg)

*Figure 1　The loop: material enters from all sides and passes through Read, Organize, Verify, and Keep. Human-confirmed conclusions return to the loop. The empty dashed circles are reserved for future use.*

Each step produces a file or record with its source and SHA-256 hash. The next step accepts the previous output only if its fingerprint matches.

| Step | Output | Storage |
|---|---|---|
| Read | Copy of the original, or registration of a note from a connection | `inbox/`, research database `connector_document` |
| Organize | RawMD, CleanMD, chunks, vectors, Card, Analysis. Versions and entries of the Card | Task output folder, Chroma, `chunk_vectors.sqlite3`. `library/card_versions/` |
| Verify | Excerpts, answers, citations | `research_workspace_v1.sqlite3` |
| Keep | Knowledge notes (derived material) | Same as above, plus a Markdown copy |

### 2.2 Processes and Channels

`Memorive.exe` is a single executable. Its options select the component to run (`product/desktop/app.py`):

| Process | Option | Responsibility | Lifecycle |
|---|---|---|---|
| Window | None | WebView2 page, `ProductApi`, Research Chat, Library | One per dataset. A second launch writes the target to the activation queue and exits. |
| Background service | `--desktop-service-mode` | Settings, model calls, paper processing, scheduled tasks, storage moves | Started by the window. Can continue after it closes. |
| Agent, plugin | `--memo-agent` | MCP over stdio or line-delimited JSON for plugins | Started and stopped by the other application |
| Skill | `--memo-bridge`, `--memo-sources` | Run Skill scripts on a computer without Python | One command per invocation |
| PDF conversion | Internal | Isolated PDFium conversion. A crash leaves the service running. | One invocation per paper |
| Citation links | Launcher with `--memo-evidence-links` | Waits on `127.0.0.1` for the page links in an Agent's answers, and opens the window first if it is closed | Started by an Agent access of the packaged program, and stays after the window exits |
| Update, self-check | Internal | Offline maintenance. Does not construct `ProductApi`. | One invocation |

**Window to service** uses a loopback connection (`desktop/service/`). The service writes its port to an endpoint file. The window provides the secret via an environment variable, with no write to disk. The connection begins with a one-time HMAC-SHA256 challenge: a 32-byte nonce, valid for 30 seconds and invalidated after use. The peer must be a loopback address. Frames contain length-prefixed canonical JSON and are capped at 1 MiB. NaN and extra fields are rejected. After disconnect, only allowlisted read-only methods reconnect and retry automatically. Write operations are never sent a second time. The 6 methods that issue model requests have no timeout.

**Page to Python** uses only `window.pywebview.api.call(method, params)`. Each method must be allowlisted in `desktop/api/common.py`. `ProductApi` routes calls to the owning subsystem.

Paper processing runs in the service because it takes time and occupies model resources. Research Chat runs in the window because it reads and writes conversations interactively. Both send model requests through the same service gateway ([Chapter 7](#7-model-calls)), centralizing queuing, call records, and key management.

### 2.3 Seven Subsystems

| Subsystem | Responsibility | Exclusive writes |
|---|---|---|
| `desktop` | Window, service, settings, current tasks, messages, work log | Settings, window state, messages |
| `documents` | Inbox, workflow, Card, checks, library, storage locations | Paper outputs, task folders, storage registry |
| `research` | Research Chat, retrieval, the Agent interface, literature discovery, reports, AI updates | Research database, research vectors, run folders |
| `sessions` | Conversation import, recording, refinement | Session archive |
| `models` | All model calls: three paths, CLI, call records, scheduling | Call records, model snapshots |
| `exams` | Model exams | Exam plans, results, scores |
| `platform` | Folders, tasks, locks, logs, language, keys, PDF | Task database, logs |

![Figure 2](figures/d-areas.jpg)

*Figure 2　The seven subsystems and the direction of calls. The window calls the business subsystems, which call the model subsystem. Any subsystem can use the platform layer.*

Partition by data ownership. Only one subsystem writes a given dataset. Other subsystems obtain it through the owner and leave its files unopened. Storage changes and disk moves need a change in one place. `platform` imports no business subsystem. `DEVELOPING.md`, "How a feature runs," lists the remaining upward dependencies. Clean them up when touching the relevant code.

**Code and tests.** `memorive/desktop/api/` and `memorive/desktop/service/`. `tests/run_tests.py` redirects all data folders to temporary locations before running tests. Running `pytest` directly triggers the guard in `tests/conftest.py`.

## 3 Paper Processing

### 3.1 Nodes

![Figure 3](figures/d-paper.jpg)

*Figure 3　The nodes for one paper. Teal nodes write and purple nodes check. Prefer models from two providers. Logic review reads the text from 01, runs when selected for the paper, and goes to the user with the other results.*

| Node | Input → Output | Model |
|---|---|---|
| `01_DOCUMENT_INGEST` | Original → RawMD → CleanMD → Chunks | Only on pages that need vision |
| `E2_DATA_REVIEW` | RawMD → numeric check report | None |
| `02_CHUNK_EMBEDDING` | Chunks → vectors | Embedding model (optional, off by default, needs the vector component, [9.5](#95-installation-uninstallation-and-reinstallation)) |
| `03_CARD_DISTILL` | Chunks → Card | Chat model |
| `04_CARD_CROSS_CHECK` | Card + chunks → item-by-item checks | Chat model, preferably from a different provider |
| `05_CARD_ADMISSION` | Checks → Card status and confidence per item | None |
| `06_CONTEXT_PACK` | Text chunks, Cards, optional vectors → context pack | Paper text or model from 02 |
| `07_ANALYSIS` | Context pack → Analysis | Chat model |
| `08_JUDGMENT_CROSS_CHECK` | Conclusions + cited chunks → rebuttals | Chat model |
| `09_HUMAN_FINAL` | Human review of Card (and Analysis) → confirmation record | None |
| `E2_LOGIC_REVIEW` | RawMD → reasoning review report | Selected separately. API, CLI, or local. |

The nodes a task runs are set by its processing plan. The plan is part of the workflow definition (`processing_plan: {version, kind}`, definition format `MemoriveCoreWorkflowDefinition-v3`), and `nodes` lists only the nodes of this run. Every plan has 09:

| Plan `kind` | Version | Nodes | What 09 shows the person |
|---|---|---|---|
| `base_card` | 1 | 01, (`E2_DATA_REVIEW`), 02–05, 09 | Card |
| `card_with_analysis` | 1 | The nine; new tasks add `E2_DATA_REVIEW` | Card, Analysis |
| `analysis_for_card` | 2 | 06, 07, 08, 09 on a card another task delivered ([3.4](#34-analysis)) | Analysis |

The plan comes only from the 07 switch in Settings (`workflow.nodes[analysis].enabled`). The Inbox has no per-paper choice. A new install has it off and makes base cards. Earlier versions always ran the analysis, so moving settings to v8 turns the analysis on (`keep_analysis_on`), and the migration receipt records `analysis_kept_on`. When an upgrade finds the earlier data folder in use but no settings file (for example, `settings.json` was deleted before the upgrade), `update_maintenance` also writes settings with the analysis on (`settings_initialized_for_upgrade`). Only a new install, or a settings file deleted outside an upgrade, gets the default.

At the first successful dispatch the plan is frozen into the task with the workflow definition, model snapshots, and prompt versions. Restart, resume, retry, and rollback all use the frozen copy, so later changes to Settings do not touch it. The readiness check before the start covers only the nodes this plan uses, so a model left unconfigured does not block a run that never calls it. Runtime overrides apply only to nodes that have yet to start and only to this task (`TaskControlStore`). An older definition without a plan is read by its shape. Nine nodes, or ten with the data review, read as version 0 of `card_with_analysis` and can resume, with their prefix numbering unchanged. Eight-node tasks from development builds before v1.01 are read-only, and resume or retry gives `CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED`. An unknown plan version is refused (`CORE_PROCESSING_PLAN_VERSION_UNSUPPORTED`). Only one task per paper runs at a time. Nodes from different papers run in parallel in their own queues, with a combined capacity of 9.

**A paper's result** is read once per task by `documents/workflow/outcome.py`, and **Current Tasks**, the Inbox, and the Library all use that reading. The delivery record `worker_result.json` keeps in `metrics` the plan version and kind, the results of 04 and 08, the card reference `card_ref`, and the analysis versions `analysis_versions[]`. A result that differs from the workflow in Settings is one of four states:

| State | Record | The page shows |
|---|---|---|
| Not in the plan | `analysis_disposition=NOT_PLANNED` | **Base card** |
| Skipped by the user | Skipped by setting when the run reached the step: `checks[node].outcome=SKIPPED_BY_USER`. Turned off in settings with no check record yet: `SET_TO_SKIP`, with `chosen_in` set to `TASK` (an override for this run) or `WORKFLOW` (the workflow settings) | **Review skipped** |
| Failed | `control_state=FAILED`, with `failed_node_id` naming the node. When all steps finished and the hand-over to the Library failed, `failure_stage=delivery` and no node | The failed step; **Delivery failed** |
| Missing | `products[product].availability=MISSING`: `BINDING_MISSING` means never registered, `FILE_MISSING` means registered and the file is gone. A storage location that cannot be reached gives `OFFLINE` | **Missing files: n**; **Unreachable** |

The products a task should have follow from its plan (`expected_products`). Missing files are checked against the current storage location, and the check time is recorded.

### 3.2 Conversion, Cleaning, Chunking, and Embedding

**PDF** (`processing/engines/pdfium/`): PDFium extracts text page by page → resolves unmapped glyphs at font level → removes headers, page numbers, and line numbers → detects tables → writes headings, paragraphs, and tables. Each page starts with `<!-- memorive:page:N -->`. Every later step preserves it, and citations take page numbers only from these markers.

Glyph resolution has three cases. If the embedded font program's SHA-256 is in the reviewed lookup table, use that mapping even if the PDF's own mapping differs. For unmapped text fonts with a letter distribution consistent with European languages, use Adobe StandardEncoding and mark the result as inferred. Write U+FFFD for the rest.

| Page condition | Handling |
|---|---|
| No text, fewer than 50 characters on the page, more than 20% U+FFFD, a hidden OCR layer, or glyphs drawn where spaces should be | Render at 200 dpi and send to a vision model |
| Vision succeeds | Cache by source, image, prompt, and model. Reprocessing incurs no further charge. |
| No vision model and the entire document appears scanned | Stop with an explanation. Do not process a partial document. |
| Legacy font or PDFium cannot open the file | Use request and response files if Memorive-PDF is available. Otherwise use PDFium's result or reject the file. |

Memorive-PDF is a separate program (AGPL, PyMuPDF). The main application imports none of its code. Word, PowerPoint, Excel, and text use markitdown.

**Cleaning** removes only lines that repeat across pages, fall within the first or last 2 lines of a page, and have no more than 80 characters. It joins lines only within ordinary paragraphs and leaves page markers, headings, tables, lists, captions, and formulas intact. Counts by category go in `clean_report`. **Chunking** (schema 7) splits at sections, paragraphs, tables, and captions, with no length limit. It keeps tables and sentences whole. A table spanning adjacent pages becomes one chunk with a page range if the columns match and the second part repeats the header. Convert `10<sup>15</sup>` to `10^15`. Each chunk has an ID, hash, section path, and page number.

**Embeddings** are computed and validated in memory for the whole paper before writing. A failure midway leaves no partial paper. A collection cannot mix embedding models. Write to two stores. Chroma serves 06, and its library comes in the separately downloaded vector component ([9.5](#95-installation-uninstallation-and-reinstallation)). `chunk_vectors.sqlite3` serves research retrieval, with unit-normalized half-precision vectors and chunk text, so searches avoid Chroma and need not open outputs that may be on another drive.

### 3.3 Card

Three calls: six core fields, `key_data`, and supplemental blocks.

| Part | Structure |
|---|---|
| Core | `research_question`, `research_object[]`, `method[]`, `key_results`, `author_conclusion`, `boundary_conditions[]` |
| Anchors | `source_anchor.by_field[field] = [{chunk_id, quote, section_page, items}]`. An anchor of a list field names in `items` the items it supports (card schema v7) |
| `key_data[]` | `{value, unit, metric, sample, stat, quote, chunk_id, needs_review}` |
| Supplemental | Comparisons, each with its own anchors. Limitations and outlook stated by the authors, with quotes. Terminology, citations |

The model supplies `chunk_id`. The program looks up `section_page` in chunk metadata. If an ID does not exist, ask for one targeted repair. Drop the anchor if it is still invalid. Reject the entire Card if any field has no anchors left. Every anchor needs a quote. Copy a missing one again from its passage. If no single passage supports it, leave the quote empty with the reason (`quote_gap`). A `key_data` failure also rejects the Card. A supplemental-block failure drops only the supplemental block. Split long papers according to model capacity, with up to 64 segments and two splitting levels. Merge the facts from each segment before building the Card.

**Cross-check (04)** has an initial and a final review. Retry invalid response formats up to twice for each, and split a Card with much content into batches. Check each item of a list against its own anchors only. Check key numbers, and claims that the paper does not state something, against the whole paper. Check a comparison against the tables that list its groups, together with their captions and column names. Rules:

| | Violation | | Violation |
|---|---|---|---|
| R1 | Changed strength of an assertion | R6 | Conflated research subjects with characterization samples |
| R2 | Omitted a step or group that changes the method | R7 | Replaced a substantive term with a different concept |
| R3 | Changed a number, range, ±, n, or significance | R8 | Supplied chunks cannot support the claim |
| R4 | Changed the scope of subjects, stages, samples, or controls | R9 | Clear alteration or fabrication |
| R5 | Changed conditions or qualifications | | |

Classify each violation as `direct_conflict`, `explicit_omission`, or `missing_from_given_chunks`. The first two require verbatim quotes from the Card and the source. The program checks that the quotes exist. The third only counts as R8 and flags a questionable anchor without asserting absence from the full paper. Combine the findings into one allowlisted repair request to the original model, then have the same reviewer inspect only the diff. Keep the rest of the Card as written. If a repair turns an item into an answer to another question, such as a different metric, do not use it. Keep the original item with its doubt for a person to judge.

**Table checks of comparisons** (`card_review/comparison_checks.py`) call no model. They only flag, and the numbers stay as written. A comparison is flagged when it states one condition and its number stands in the table of another, with the numbers and table numbers of both (`card_review/table_conditions.py`). There is no list of conditions. They come from what differs between the captions of two tables and the heads of the same column. A number is read with the word beside it, such as pH 7 or ESI(−), and values are compared with their units and rounding. The numbered tables of the whole paper are read, and the row and column names must be the same. A difference stated in a table is also computed again. How row names, column names, and captions are read is shared with the sentence check in `documents/processing/table_words.py`.

**Admission (05)** converts review results into confidence per item: `verified` (checked and violation-free, the only state eligible for direct citation), `anchor_uncertain`, `flagged`, and `unknown`. Checks can produce false positives, so violations change flags only and leave the Card in place. Quarantine a Card only if the check itself repeatedly fails or a human rejects it. If the Card and check use the same provider, record lower confidence and show a persistent warning on the page.

### 3.4 Analysis

**06** Selects candidates from paper text, uses the vector space of 02 when enabled, falls back to text on a recognized index read failure and builds a context pack. Reserve 3 slots for counterexamples. Pack protected counterexamples first, then the rest by weight. Include or drop each block whole. `estimated_tokens ≤ token_hard_limit` always holds. Compute the limit from the selected Analysis model's capacity and report exclusions in a message. **07** Answers a fixed set of questions and attaches `chunk_id` to conclusions. **08** Asks the model to rebut the conclusions using only the conclusions and their cited chunks, without the full text or reasoning. Disputes are `overstatement`, `distortion`, `unsupported`, or `out_of_scope`. This step does not change Card status.

**Ask an analysis** (`documents/workflow/card_analysis.py`) puts one question to a delivered card in a task of its own, with the plan `analysis_for_card`. The Inbox records a `CARD_ANALYSIS` item that refers to the card and holds no file. The dispatch intent freezes the question word for word (at most 4,000 characters), the card and the chunks of the same task (by task, product, and hash), and the embedding model the card's task used. The worker first copies the card and the chunks into the new task's own folder (`card_analysis_input`), checked against their hashes, and the executor reads only these copies. If a file is gone or changed, the task stops at its first step with the reason. 06 uses vectors only when the card's task used the embedding model that Settings use now. Otherwise it uses the chunks alone and records the reason in the 06 config.

- **Request.** `inbox.request_card_analysis` takes a request key. The same key with the same card and chunks and the same question returns the first receipt. Another card, other chunks, or another question gives `CARD_ANALYSIS_REQUEST_CONFLICT`. Asking again means a new key, a new task, and a new analysis version. When 07 (or 08 while it is on) has no usable model, the answer is `NOT_READY` with what is missing (`MODEL_NOT_CONFIGURED`, `MODEL_CREDENTIAL_MISSING`), and nothing is kept. When the card's task cannot provide the card or the chunks, the request is refused with the reason (`CARD_ANALYSIS_…`). `analysis_on` in `inbox.card_analysis_readiness` is the 07 switch in Settings. It decides only whether the desktop shows the question box. Agent requests are not refused for it.
- **Versions.** Each such task delivers its own context pack, analysis, check, and 09 review package, and records in `analysis_versions` of `worker_result.json` the card it was based on (`based_on_card`: paper, task, product, hash). The Library hangs the versions under that card. A version is identified by its task and hash, so two runs with the same text are two versions. A version whose card is no longer the one the paper shows is marked **From an earlier card** and stays listed. A version confirmed in review whose file is there leaves the Ask an analysis section and joins the paper's file list, after the card's own files and before supporting files such as RawMD, as Analysis.md with the time it was made.
- **The card stays as it is.** The files, bindings, and review of the card's task are not changed, and the card's hash stays the same. Confirming an analysis is recorded per version (task and hash) under `subjects` in the review state file. It does not confirm the card, and the card's confirmation does not cover it.

### 3.5 Two Reviews

**Numeric checks** (`data_review/engine.py`) use no model. Use `Decimal` / `Fraction` throughout and compare with rounding intervals. Fixed limits live in `data_review/policy.py` and stay out of Settings: 4,000,000 bytes of text, 20,000 numeric values, 200 rules per paper in total, and 20 seconds per run (checked at each step). Five outcomes: compatible, incompatible, insufficient information, input issue, and not applicable. Use yellow if any result is incompatible. Use green if at least one check completed, coverage was unrestricted, and all results were compatible. Otherwise use no color.

Automatic rules use explicit syntax only and come from five sources: printed arithmetic `printed_arithmetic` (addition, subtraction, multiplication, and division written in the text); percentage tables `table_percentage` (unweighted count, denominator, and percent columns, or `n/N (%)` cells; skipped if a footnote says the values are weighted); p-value range `p_domain` (text or table columns clearly labeled p lie in 0–1); SD and SE range `spread_domain` (table columns labeled SD, SE, or SEM are not negative); and written `SE = SD/√n` `explicit_sd_se` (the formula and all three values in one passage). Which sources run and the number of automatic checks per paper (1–200) are set at node D of **Workflow Model Mapping** in Settings and stored as `settings.workflow.numeric_review`. The default is all sources and 200. When a new task is dispatched, this choice is frozen into `workflow_config.numeric_review_policy` (policy version 1) together with the rule version `ExplicitNumericRules-v7` and format version `LiteralNumericFormats-v6`, and the run reads the frozen copy. Tasks from before v2.10 have no policy and use all sources and 200. A policy whose versions do not match the program is refused (`NUMERIC_REVIEW_POLICY_UNSUPPORTED`). Old tasks are not recomputed under new rules.

Human-bound rules are entered under **Numeric check rules** for the paper in the Inbox and saved with the Inbox item (`data_review_bindings`). The source switches in Settings do not affect them, and they take their share of the 200 first: automatic rules get at most the smaller of the per-paper limit and 200 minus the number of human rules. A human rule with the same id as an automatic one replaces it. Each value needs its literal form and a source passage that locates it uniquely. There are ten rule types. Printed arithmetic and the ranges are generated by the program only. A human can bind the eight below. Missing conditions count as insufficient information.

| Rule | Values | Conditions |
|---|---|---|
| Proportion and counts `percentage` | count, denominator, percent | unweighted counts |
| Sum of parts `sum` | parts, total | mutually exclusive parts, exhaustive parts |
| SD / SE relationship `sd_se` | SD, SE, n | SE definition: independent, equally weighted mean |
| Cross-check the same quantity `cross` | left and right values | explicitly the same quantity |
| Discrete mean `grid_mean` | mean, n | discrete step, origin, equal weights |
| Statistic and p value `test_p` | statistic, p | distribution (normal, t, chi-square, F), tail (two-sided, upper, lower), adjustment (unadjusted only); t and chi-square need degrees of freedom, F needs numerator and denominator df |
| Confidence interval and p value `ci_p` | lower and upper endpoints, p | test–interval relationship (only an interval that inverts the same two-sided test is checked), significance level, null value |
| Raw-value summary `raw_summary` | raw values; optional reported sample size, mean, SD | missing values (none), weights (equal), SD definition (sample or population); comparing with reported values needs confirmation that the raw values are the complete, exact inputs to the summary |

Each type also takes a rounding method: nearest, toward zero, or not rounded. The report records the settings used and, for each source, how many rules were found, selected, left unchecked because of the limit, or replaced by human rules.

**Logic review** (`data_review/logic.py`) chooses a request form based on capacity. Send the full text if it fits. If only the deduplicated text fits, use a lossless dictionary of line segments. Otherwise split into at most 64 segments and make one additional cross-segment comparison call containing only segment inventories and selected source lines. Findings must cite source lines, which the program checks verbatim. `PRIORITY` requires explicit conditions, two distinct passages, an impact on the main conclusion, exclusion of alternative explanations, and no missing material. If any is absent, downgrade to `CLARIFY` with a reason. Use red for any `PRIORITY`, yellow for any `CLARIFY`, no color for limited review, and green otherwise. Local model requests stay within 24,000 bytes. Set context on demand and check the reported token count on return. Insufficient coverage counts as not checked. Include up to 24 numeric check results as leads.

Comments on both reports are stored separately. The reports themselves are sealed by hash and immutable.

Each published report is saved in the paper's folder as `checks/history/<report id>.md`; the task binds this file and the Library lists it. The latest one is also written to `checks/data.md` or `checks/logic.md`. Reports published by earlier versions sit beside the products as `<report id>.md` and are still read there. The Library lists the numeric check report as DataReview.md and the logic review report as Logic review report.md. Only the shown name differs; files and contents stay as they are. The label after a report is one word: No concerns (green), To clarify (yellow), Concerns (red), Limited (no red, yellow, or green), Outdated (the input or task version behind the report has changed). The full sentence is in the hover tip.

### 3.6 Stop, Retry, and Reprocess

See [10.5](#105-task-database-and-state-machine) and [10.6](#106-checkpoint-resume). Within a node, retry transient failures up to the configured count ([Chapter 7](#7-model-calls)). Do not retry output length limits. Cancellation takes effect before the next call. Wait for in-flight calls and record charges.

| When a task does not finish normally | Rule |
|---|---|
| Retry with another model | A failed node can change models before `current_task.retry`. The new task resumes from the checkpoint. Write the override into this task only (`core_task_controls/`). |
| Delete a failed task | `current_task.delete_failed` first calls `inbox.release_failed`. The item returns to `QUEUED` without dispatch. Turning on automatic execution next starts it with the settings in effect at that time. If a task in the reprocessing chain succeeded, mark the item `HANDED_OFF` and point it back to that task. |
| Library | Project only the check reports (`partial_result`). Show the corresponding failure, canceled, paused, or processing status, with no confirmation. |

### 3.7 Card Versions, Entries, and Notes

**Versions** (`documents/library/card_versions.py`). Each Card a task delivers is registered as a version of the paper in `library/card_versions/<hash of the original>/`. `paper.json` lists the versions and the current one, and `v/` holds two files per version. The version ID is the hash of the card reference, so delivering one Card twice makes one version. Registration follows task success. Its failure does not affect the Card: the task shows **Not registered**, and refreshing the Library completes it without calling a model. Cards made before 3.00 are registered once at the first normal start, also without a model. A project reads the version of the Card it took in, and later Cards do not replace it.

**Entries** (`documents/card_distillation/entries.py`). A key number, a limitation, or a comparison is an entry. Its ID is fixed in the version where it first appears. A later Card keeps the ID only when exactly one entry on each side stands at the same place of the paper: the same cell of the same table for a key number, the same quoted passage for a text entry. Any other entry gets a new ID, with a list of the earlier entries it may correspond to.

**Notes** (`research/workspace/entry_notes.py`). What a person writes beside an entry belongs to one project and is stored in `records/entry_note.jsonl`. A note follows its entry if the new Card still has that ID. Otherwise it waits at the end of the Card for a person to link it again, and the program does not guess. No Card, index, or Agent method reads it.

**Cards handed back by an Agent** (`documents/library/agent_cards.py`, `research/workspace/card_drafts.py`). Every part must carry the paper's own words. The desktop looks for each quote in the paper's chunks, and a number must appear complete in its own quote. Admit the Card only when all are found, with every credibility `unknown`, and register it as a version that is not current. After a person opens and adopts it (`library.confirm_card_version`), it becomes the current Card and enters that project. The replaced version is kept and can be restored. No model is called.

**Code and tests.** `memorive/documents/`. `tests/modules/document_processing/`, `tests/test_pdf_reading.py`, `tests/test_storage_moves.py`, `tests/test_literature_review_flow.py`, `tests/test_logic_review_checks.py`, `tests/modules/evidence_review/test_repair_flow.py`, `tests/test_card_entries.py`, `tests/test_card_entry_versions.py`, `tests/test_entry_notes.py`, `tests/test_card_drafts.py`.

## 4 Answering a Question

### 4.1 Materials and Excerpts

| Material | Source |
|---|---|
| `original`, `cleaned`, `card`, `analysis` | Four paper outputs. Add them together when adding the paper to a project. |
| `paper`, `document`, `note`, `annotation`, `bibliography` | Obsidian, Zotero, and folder connections |
| Attachment | Belongs to one conversation |
| `confirmed_knowledge` | Human-confirmed conclusion |

Split excerpts on line boundaries, ending at 1,800 characters and breaking at page markers. The ID is `ev_` followed by the first 32 characters of the SHA-256 of the material, document hash, page, and start and end lines. A file change therefore changes the ID. `EvidenceIndex.read` is the sole read path. The material must be active, the connection enabled, the file and original hashes unchanged, and parent excerpts recursively valid. If supplied, `expected_hash` must match. Errors: `EVIDENCE_NOT_FOUND`, `EVIDENCE_INACTIVE`, `EVIDENCE_STALE`, `EVIDENCE_VERSION_CONFLICT`, `EVIDENCE_CYCLE`. Hash each file once per task.

Material in a temporary conversation stays in that conversation. Other conversations and Agent clients cannot see it, and it produces no public events.

A project's connected folder needs no manual refresh (`memo.index_refresh`). It is looked over when the materials panel opens, when the window returns to the front, and after Memorive changes the project's materials. Files with the same size and modification time are not read again, and an excerpt's hash is still checked when it is read. Files that cannot be read are listed by fixed codes (`ENCRYPTED`, `TOO_LARGE`, `NEEDS_OCR`, and others), which the page puts into words with a retry beside them.

### 4.2 Seven Steps

![Figure 4](figures/d-answer.jpg)

*Figure 4　The seven steps for one question. Only three can send data out. With local models, those three also stay on this computer.*

| Step | Function | Detail |
|---|---|---|
| 1 | `AnswerVersions.enqueue` | Freeze the model snapshot, style, memory, material scope, and conversation path. Write a `QUEUED` task. |
| 2 | `AnswerJob.start` | Check cancellation and shutdown, then transition to `RUNNING`. |
| 3 | `gather_evidence` | Search terms → retrieval → context packing. A comparison with fewer than two papers returns `TENSION_NEEDS_TWO_PAPERS`. |
| 4 | `build_request` | Add excerpt IDs to the schema's `enum`. Recheck that the context fits and has not changed. |
| 5 | `ask_model` | Use the [Chapter 7](#7-model-calls) gateway. If no model is available, list the first 8 excerpts. |
| 6 | `check_answer` | `answer_fault`: response is not an object, is missing fields, is empty, or cites an excerpt that was not supplied. |
| 7 | `save_answer` | Recheck that inputs have not changed. Write the answer, citations, usage, and coverage in one transaction. |

Cancellation sets `CANCELLED` immediately and is checked between steps. Discard results from calls already in flight and record usage as `late_usage`. On restart, `QUEUED` and `RUNNING` become `INTERRUPTED`. If the settings service retained the result for that snapshot, save it through the normal steps with the evidence from that attempt. The request is not resent.

**Version tree.** A question records `parent_answer_id` and an answer records `question_id`. One question can have multiple answers. `selected_answers` determines the displayed path. Retrying an earlier question opens a branch.

### 4.3 Retrieval

**Search terms** (`search_words.py`): make one low-reasoning request with the question, previous questions, and the source language. Send no material. Ask for at most 24 terms in the source language. Ask once more if most terms use a different script. If the request fails, use the question's own terms.

**Tokenization** keeps decimal points and percent signs with numbers and preserves identifiers like `L192F` and `QR-7714` whole. Use bigrams for Chinese characters and kana, and stemming for English.

**Scoring** splits an excerpt into 600-character windows with a stride of 450 and prepends the title. Use BM25 (`k1 = 1.2`, `b = 0.6`). Use the best window score for the excerpt.

![Figure 5](figures/d-merge.jpg)

*Figure 5　Combine the available search results by rank, then rerank by weight.*

| Channel | Contents | Availability |
|---|---|---|
| Lexical | Question terms plus generated search terms. If vectors are available and generated terms are absent, use rare terms only so common terms do not dilute the scores. | Always |
| Vector | Cosine similarity of the question and each window. Excerpts without vectors use their lexical rank in this channel. | Vectors available |
| Rare term | Terms occurring in no more than 1% of windows, with a minimum threshold of 3 windows | Generated terms and rare terms available |

Fusion: `Σ 1/(60+rank) × 61/channels`. Omit any channel contribution with a score of 0. Take the top 64, then add the leading excerpt from each document (two for specified materials), capped at 96 candidates.

Research follows 02 by default. Turning it off uses text search. A separate research model remains active. Each window vector is the overlap-weighted mean of the chunk vectors it contains. A match requires three consecutive identical words, and overlaps below `0.3` are omitted. On 23 questions over 30 real papers and 120 questions over 120 fictional papers, this performs about as well as embedding windows directly. Using only the nearest chunk performs noticeably worse and ranks short chunks too high. A different embedding model can be selected. Local embeddings are filled in automatically. Cloud embeddings require a user action. The question goes to the step 02 service only when the conversation uses a cloud model.

**Weights**:

| Group | Signals (default weights) |
|---|---|
| Relevance | Fused rank `.45`, semantic score `.20` |
| Authority | Manual `.15`, source rules `.10`, notes `.07`, citations received `.03` |

Renormalize missing signals within their group only. Use neutral `.5` if all authority signals are absent. Multiply derived material scores by `.65` (synthesis), `.8` (concept), or `.95` (annotation). When a project has **Record recent questions** on, words asked about in the last 30 days add at most 8%, with a 7-day half-life. Optional semantic scoring considers only the top 32. A matching counterexample outside the cutoff takes the last slot. Supply up to 24 excerpts per answer and at most 6 per document. Treat more than 60% overlap in four-word sequences as duplicate. Weights change order only.

**Presets and limits** (`research/ranking/research_policy.py`). **Normal Mode** offers four presets. The six percentages are for rank, semantic score, manual weight, source rules, notes, and incoming citations, in that order.

| Preset | Weights |
|---|---|
| Balanced research (default) | 45 / 20 / 15 / 10 / 7 / 3 |
| Find source passages | 60 / 15 / 5 / 10 / 7 / 3 |
| Compare papers | 40 / 30 / 10 / 10 / 5 / 5 |
| Reuse research notes | 35 / 25 / 20 / 10 / 7 / 3 |

Set weights in **Advanced Configuration**. The total must be 100. Bounds are 30–60 for rank, 10–30 for semantic score, 5–25 for manual weight, 5–20 for source rules, 0–15 for notes, and 0–10 for incoming citations. The relevance group must total 60–85. A project can keep its own policy or inherit the global policy. Each save records a history version and a `DECISION_LOG_WEIGHT_POLICY_CHANGED` event.

**Paper search in one project** (`research/workspace/search_preferences.py`). Searching by paper ([11.4](#114-material-retrieval)) has four more settings: `paper_limit` (default 8), `excerpts_per_paper` (default 2), `preset`, and `use_recent_interests`. A project stores only what it chose and inherits the rest at read time. A change is first previewed with the values before and after, and is saved only with the basis the preview gave. If the basis changed, the change is refused (`PREVIEW_STALE`). Each change is one line and can be undone. If the same setting changed again since, the undo writes nothing and returns both values. When the project's weights change on the settings page, the preset gives way in the same transaction. Research Chat is not affected by these four.

### 4.4 Context Packing

Budgets: 16,000 characters for low usage, 40,000 for balanced, and 64,000 for detailed. Balanced with a local model uses 24,000. Include the first 4 excerpts whole. For the rest, include the matching window, extending each side by up to 120 characters to sentence boundaries. With at most 32 materials, their full pages are also candidates and receive half the budget. For each material, select one main finding first, then qualifications and conditions, then spread the rest across pages. Use any remaining space to replace partial excerpts with whole ones. Include 4, 8, or 16 recent conversation turns according to the preset and compress earlier turns into a sourced summary.

### 4.5 No Material

When retrieval retains no excerpt, switch to a different rule set and schema (`no_material.py`). State what is missing and what materials could answer. An optional `[AI]` background paragraph is collapsed, is ineligible for citations, and creates no knowledge draft. Remove any sentence containing numbers from either paragraph, except numbers in names such as ResNet-34 and numbers from the question itself.

### 4.6 Claim-by-Claim Review

On demand and billed separately (`answer_evidence.py`). The reviewer must belong to a recognized, different model family. Split sentences into atomic claims, attach their cited excerpts, and flag whether the source contains the numbers in each sentence. The model assigns `SUPPORTED`, `PARTIAL`, `CONFLICT`, or another verdict. A support verdict requires an excerpt, and the program checks the quote again. When the sentence and its quotation use different languages, `_compare` checks numbers and units only. Any mismatch yields **Needs review**.

### 4.7 Knowledge

A draft contains a title, claim, scope, limitations, and 1 to 24 excerpts. States: `review_pending → active / rejected`, `active → retracted`. Acceptance writes a Markdown copy, registers it with its cited sources, and adds it to the index. A revision is a new draft linked to its predecessor. Acceptance retires the predecessor. A change to an excerpt or source immediately invalidates it for retrieval. The default review reminder is 180 days.

Each version stores the reason given, who proposed it, and every decision by a person (accepted, rejected, or retracted, with time and reason). `judgment_history.py` strings the versions of one entry together for **Knowledge** and for Agents, and rereads the cited excerpts on the spot. A missing reason is `null` and is not filled in.

**Code and tests.** `memorive/research/workspace/`, `research/ranking/`. `tests/test_research_qa_flow.py`, `tests/test_research_search.py`, `tests/test_answer_saves.py`, `tests/test_answer_followups.py`, `tests/test_evidence_index.py`, `tests/test_search_preferences.py`, `tests/test_judgment_history.py`.

## 5 Finding New Material

Periodic reports work as before. From 3.00, the interface does not offer literature discovery or AI updates. Their code and existing results remain, and this chapter describes the code.

The research runtime (`memorive/research/runtime.py`) runs one of three kinds of jobs at a time. Each run gets a folder `research/runs/<id>/` containing `request.json`, `state.json`, `result.json`, and `result.md`. On completion, add it to the Library and send a message. Stages: `QUEUED → COLLECTING → COMPOSING → PUBLISHING → NOTIFYING`. Delivery failure triggers delivery repair only. Retrieval and model calls do not run again.

| | Literature discovery | Periodic reports | AI updates |
|---|---|---|---|
| Trigger | Human or every 1–365 days | Period with results | Human |
| Input | Query expressions for confirmed research directions | Changes in a day, week, or month | Three fixed official endpoints |
| Model | None | Once, skipped only on failure | Once |
| Program checks | Bibliographic identity and limits | The program enumerates changes first | Source IDs and links |
| Partial failure | Keep received items | Catch up on missed periods next time | Do not publish if links fail validation |

### 5.1 Research Opportunities Found Earlier

From 3.00, Memorive no longer searches for research opportunities, and neither answers nor tasks handed to Agents ask for them. The code and prompts of the search are removed. The ledger `research/opportunities.json` that earlier versions wrote is still read (`opportunities/runs.py`). The weekly report lists its divergences and condition differences and leaves out dismissed ones. Reading does not change the file.

### 5.2 Literature Discovery

Expand search expressions by research area (`directions.py` and `query_plan.py`). All seeds and pages share a fixed request budget (`acquisition.py`). Resolve identity by DOI, arXiv, and PMID first, then by title and author. Record version relationships between preprints, conference papers, published versions, and author manuscripts. Flag conflicting IDs without merging automatically (`identity.py`). The Library's identity index (`work_index.py`) can check for an existing paper without opening a PDF. Build each batch from five weighted channels (`CORE`, `ADJACENT`, `BRIDGE`, `HORIZON`, and `COVERAGE_REPAIR`), then enforce caps by author, institution, journal, source, and research area. Identical inputs produce the same batch. Feedback goes into an append-only ledger. A lack of action, timeouts, and undecided items supply no signal. Return a dismissed item only after events such as formal publication of a new version, legal availability, a correction or retraction, or a material change in citations. Ignore title and formatting changes.

### 5.3 Periodic Reports and AI Updates

Reports use Asia/Shanghai boundaries for days, weeks (Monday to Monday), and calendar months. Results include processing, refinement, failures, and disagreements. Reads, clicks, and newly received citations do not count. AI updates use only OpenAI and Google DeepMind RSS and Claude Code GitHub releases, with a body limit of 2,000,000 bytes per item. No search or credentials. Each item must cite a source ID.

**Code and tests.** `memorive/research/opportunities/`, `discovery/`, `recommendations/`, `reports/`, `briefing/`. `tests/test_research_discovery_feedback.py`, `tests/modules/literature_discovery/`, `tests/test_receiving_schedule_and_report_windows.py`, `tests/test_briefing_sources.py`.

## 6 Conversation Processing

### 6.1 Sources and Archive

| Source | Path |
|---|---|
| Local Codex and Claude Code sessions | Read their session files only. When Codex has only an index, find the file by the session ID in its filename (`controller/local_cli.py`). |
| Web conversations | Browser extension recording → Downloads folder → import (`companion/`) |
| Export files | Official DeepSeek exports, Google Takeout, and others (`archive/importers.py`) |

The archive is SQLite (`conversations`, `messages`, `revisions`, `sync_runs`, `capture_aliases`). Imports never delete existing records. Recording the same conversation again creates a new revision.

### 6.2 Recording

Sites with long conversations render only a visible window. The extension reads one screen at a time and stitches the windows into a segment (`extension/recording.js`). It assesses identity, order, and continuity separately.

![Figure 6](figures/d-record.jpg)

*Figure 6　Record one viewport at a time. Use overlap between adjacent views to join them. Report gaps without guessing.*

1. If site message IDs (`source_key`) exist, equal IDs identify the same message. Its text can grow.
2. If site sequence numbers exist, use them for identity and position.
3. If neither exists, use role and text. Join only if the viewport has exactly one matching overlap with the recording. Every pair in that overlap must match, and no numbered line in the viewport may appear elsewhere. When the final line is an answer still being generated, allow either text to be a prefix of the other.

Start a new segment when a window fails to match. Merge two segments when a later window overlaps both. Skip ambiguous matches and wait for the next screen. Identical text, shared openings, and repeated short answers are insufficient on their own. The Manifest V3 extension has only `activeTab`, `alarms`, `scripting`, `downloads`, and access to listed sites. The site list is defined once in `site_profiles.py` and copied in when the extension is generated. The extension reads no cookies and makes no calls to site APIs.

### 6.3 Refinement

Use one request. Number messages as `m1…` and mask keys, Bearer tokens, emails, and cookies first (`redaction.py`). Request an overview and items, each with a type, a one-sentence description, and supporting message IDs. Validate the response in `brief.py`: up to 60 items, 2,000 characters per item, and 4,000 for the overview. Drop disabled sections. A `decision` or `next_step` without a user-message citation becomes an `ai_suggestion`. Mark numbers absent from the cited messages as `NUMBER_NOT_IN_SOURCE`. Mask the result again and save a draft for human confirmation.

The program owns the rule against treating AI statements as user decisions. A deterministic check is possible and a prompt instruction alone is unreliable.

### 6.4 Versions and Recovery

Each refinement creates a new draft. Record user changes to wording, adoption, conclusions, and reversals in a separate edit log. Rewrite the readable Markdown and preserve the machine JSON. Decide whether another refinement is needed from the conversation identity, scope, and message sequence. Renaming and resyncing do not count. A queued conversation remains an Inbox item after restart. At startup, finish tasks whose drafts were written and mark the rest interrupted.

**Code and tests.** `memorive/sessions/`. `tests/test_refinement_*.py`, `tests/test_browser_capture_*.py`, `tests/test_session_*.py`.

## 7 Model Calls

### 7.1 One Gateway, Three Paths

All requests originate in `memorive/models/validation/runner.py`. Chat uses `_send_api`, `_send_cli`, or `_send_local`. Embedding, vision, and reranking have separate entry points.

| Path | Protocol and constraints |
|---|---|
| API | OpenAI, OpenAI-compatible, Anthropic, Gemini, including streaming. Accept only public HTTPS URLs. Reject loopback, private network addresses, credentials, and query strings. Bundled and system root certificates. Proxy: none, system (including PAC), or manual. |
| CLI | Codex, Claude Code, Gemini CLI, Qwen Code, Kimi Code, CodeBuddy, and Copilot CLI. Pass arguments individually without a shell. Disable all tools that can be disabled. Custom tools use declarative templates (8 placeholder types, no brand guessing, no expression execution) and must pass a capability check first. |
| Local | Ollama, LM Studio, vLLM, llama.cpp, and others. Loopback only. Discover and verify the digest before running the model. Load context according to the request. |

Derive output length from the intersection of declared model, service, and runtime limits. If none declares a limit, use the provider's default.

### 7.2 API Relays

An API relay is a standard API service configured by protocol and HTTPS URL. There is no special branch. Select OpenAI, Anthropic, or Gemini compatibility and enter the supplied URL. Endpoints through `/v1`, `/models`, `/chat/completions`, and `/messages` are accepted and resolved to catalog and chat URLs. Each of three conditions is mandatory. Failure is explicit:

| Condition | Failure |
|---|---|
| The service has a model catalog containing the configured model ID | `API_MODEL_NOT_LISTED`, with choices from the catalog |
| The response names the model and it matches the configured name | `STRUCTURED_CHAT_RETURNED_MODEL_MISMATCH`, `…_MISSING` |
| The response includes token usage (required for processing, Research Chat, reports, and exams) | `STRUCTURED_CHAT_TOKEN_EVIDENCE_MISSING` |

The second condition catches a different reported name. The program cannot see a model substitution that keeps the name. The relay's bill is authoritative for costs. Submitted content passes through the relay. The program cannot see where the relay forwards it. The receipt uses `PROVIDER_MANAGED_UNDISCLOSED` for the destination.

**Three settings modes.** **Normal Mode**, **Advanced Configuration**, and **Developer Mode** in **Model Services & API** edit the same entry in `model_services`. The mode controls which fields are visible (`desktop/settings/contracts.py`). Advanced mode exposes three more fields and **Preview request**, which builds the request locally. They are **Reasoning strength** `api_reasoning` (blank follows the model, or enter on, off, an effort value, or a number as the thinking budget), **Maximum output** `user_max_output_tokens`, and **Authentication** `api_auth_mode` (`AUTO` follows the API format, `BEARER` uses `Authorization`, and `API_KEY` uses `x-api-key`). Developer mode adds two fields. Extra headers `api_header_refs` take credential references only and exclude headers such as `authorization`, `x-api-key`, and `host`. The request template `api_request_template` (`models/validation/request_template.py`) is a JSON body with five double-brace placeholders for `model`, `prompt`, `schema`, `messages`, and `max_output_tokens`. Each replaces a whole value. An optional `text_pointer` (JSON Pointer) locates the response text. The template's model must match the selected model. The effective output cap is the smaller of the template and program limits. Anthropic requires `max_tokens`. With a template, the body comes from it without separately applying reasoning strength. The new fields apply from the next task. Already queued tasks use the snapshot taken at enqueue time.

### 7.3 Snapshots and At-Most-Once Sending

Research Chat, reports, AI updates, retrieval embeddings, and vision use two steps (`memorive/models/execution/runs.py`):

1. `freeze`: write the selected service and model configuration together with the settings revision to `<sha256>.json`. The filename is the content hash.
2. `execute`: create `<sha256>.attempt.json` exclusively and fsync before sending. Write the result to `<sha256>.result.json`. Attempt files are never deleted. A snapshot is therefore sent at most once, including after cancellation, a crash, or a lost response.

After a crash, complete persistence from the original evidence if a result exists. With no result, wait for user action and do not automatically pay again.

### 7.4 Retries

| Condition | Resend |
|---|---|
| HTTP 408, 429, 500, 502, 503, 504, timeout, disconnect, rate limit | Yes |
| Stream breaks mid-response | Yes, potentially incurring another charge. Partial output does not count as success. |
| Completes with incomplete JSON or an empty answer | Yes |
| Output limit reached | Processing steps do not retry. Research Chat asks for a shorter response and retries once. |
| Authentication failure, denial, unsupported schema | No |

Back off 1, 2, 4… seconds, capped at 30 seconds. Waiting is cancelable. Research Chat makes at most three attempts, including invalid content. Report the issue to the model without resending the faulty text. Processing steps allow 0–10 retries, default 2. The rule lives only in `execution/retry.py`.

### 7.5 Call Records

Each call has two record layers (`models/calls/ledger.py`): `executions/` for each logical execution and `transport/` for each physical request. Both have `pre` and `post`. Use exclusive creation and fsync for `pre`. If the write fails, do not send. Record model, purpose, task, node, behavior hash, request and response hashes, byte counts, usage, state, and time. Prompts, request headers, and output are excluded. Records and price evidence are still kept. The pages show no costs or tokens. The work log counts each task's calls from these records (`desktop/work_log/call_counts.py`) and marks a count as incomplete when some cannot be read.

### 7.6 Queuing

`task_scheduler/categories.sqlite3` holds one first-in, first-out queue shared by the window, service, and Agent processes. Paper processing, Q&A, refinement, reports, AI updates, exams, and verification are separate categories. Only one category runs at a time, although several paper-processing lanes can share it. Each row stores the process ID and start time. Remove it when the process exits or its ID is reused. Nested calls bypass the queue. CLI execution has a separate resource gate keyed by executable hash and an optional account group. Only one instance of the same tool runs at once, with at most 9 in total. A question asked during paper processing must wait.

From 3.00, model scores, price catalogs, and exchange rates are no longer fetched. The external sources in the settings can still be read, validated, exported, and imported (`settings/external_sources.py`), so older settings bundles open as before.

**Code and tests.** `memorive/models/`, `memorive/desktop/settings/`. `tests/test_model_execution.py`, `tests/test_cli_structured_chat.py`, `tests/test_local_openai_compatible_chat.py`, `tests/test_work_log_call_counts.py`, `tests/test_external_sources.py`.

## 8 Model Exams

From 3.00, the pages start no exams and show no scores. In Workflow Model Mapping, each step has only **Test model connection**, which uses the service's own connection check. The exam code, the questions, and earlier scores remain, and the service still sets up the executors when it starts. This chapter describes the code.

Use fixed questions to test a model at one workflow step: Card extraction, Card cross-check, Analysis, vision, embedding, reranking, or numerical anomaly detection. Analysis cross-check has exam code, but its pack is not released, so it cannot be tested yet. Leaderboard scores measure general capability. These exams measure how well the model performs the selected step.

| Item | Rule |
|---|---|
| Size | Light, half, and full: 20%, 50%, and 100%. Select mandatory questions first, then take prefixes in a fixed order and round-robin across strata. Light ⊂ half ⊂ full. Each size always uses the same questions. |
| Answers | Reference answers never enter the request. The program scores responses. Analysis has three cohorts, and a score requires completion of all three. |
| Repairs | Up to two targeted repairs for each question type. Repairs lower the score because no one makes a second correction in normal use. |
| Freeze | The plan has a hash. Do not run if settings have changed at start. Starting uses an idempotency key. A system file lock permits only one exam at a time. |
| Cost | Show the maximum number of calls and cost cap before starting. Cancellation takes effect before the next call. Charges already incurred are recorded. |
| Identity | Score key: node, target configuration hash, and executor. Target configuration includes service, endpoint, model name, and reasoning level. Local models use a model digest. |
| Retention | One run folder per exam (plan, per-question data, and result). Full exams also produce a timestamped append-only score record |

**Detect model degradation.** Questions are fixed and scores are retained by time, so results from different dates for the same model and questions are directly comparable. `force_exam` of `start_workflow_exam` is on by default, so each run really runs again without reusing a score. Analysis is the exception: once all three cohorts finish, reuse their results (`_reuse_completed_cohort`). It cannot currently be retaken. Uses:

- A provider silently changes the version or downgrades the model. Scores differ substantially at the same reasoning level and exam size.
- A relay serves a cheaper model under the same name. The name check in [7.2](#72-api-relays) cannot detect it, but scores can show it. Configure the official service and relay separately and test each at the same step. Their target configurations differ and scores are stored separately.
- Retest after a CLI tool upgrade.

Compare results at the same node, tier, and reasoning level. Model outputs vary, so a few points of difference are inconclusive. Use the full exam and retest if uncertain. Historical scores are in `model_validation/workflow_exam_scores/`.

**Question source.** The author made up the questions, answers, scoring rules, and pictures. No paper by others was used. They are released under the MIT License (`release_materials/EXAM_PACKS.md`). The numerical anomaly questions are in the source (`memorive/exams/assets/data_anomaly/`). The packs for the other six steps (vision, embedding, Card extraction, Card cross-check, reranking, and Analysis) ship only in the released installer and portable package, in `_internal/memorive_model_evaluation/assets`. The source repository and source archives do not contain them. A build from source includes them only with `build_memorive.py --exam-packs <folder>`; without it, those six steps have no exam. `memorive/exams/resources.py` looks in the package first, then in `source/memorive_model_evaluation/assets` (inside `source/`, next to `memorive/`). The exam code for Analysis cross-check is in `memorive/exams/analysis_reviewer/`, but its pack is not released, so it cannot be tested. The questions are public and a model may have seen them, so compare scores with your own earlier ones.

**Code and tests.** `memorive/exams/`. `tests/test_exam_tiers.py`, `tests/test_scores.py`, `tests/test_specialized_exams.py`, `tests/test_data_anomaly_exam_cost.py`.

## 9 Desktop Application

### 9.1 Window and Pages

One web page runs inside the system WebView2. Sources are in `ui/integrated/`, with a folder per route and common code in `shared/`. `tools/build_pages.py` builds `bundle_integrated.html`. The build stops if source and output differ. No external resources are loaded at runtime. The first start opens Research Chat, and later starts return to the last page. Web rendering was chosen for the layout of three languages, font sizes, tables, and PDF previews. It requires a hard-coded API allowlist ([2.2](#22-processes-and-channels)).

### 9.2 Desktop Assistant and Expression Packs

The desktop assistant is a separate window. `memorive/desktop/assistant` maps tasks, errors, and messages to the current expression. `product/desktop/desk_assistant` handles drawing. An expression pack is a folder with `pack.json`. Only declared situations are recognized. Images do not affect the decision, and a faulty image falls back to the built-in one.

### 9.3 Startup

Use a fixed startup order. Locate the program and data (`active_place.py`), finish any incomplete move, take the shared data lock and verify the program is the registered version (`update_startup.py`), then open the window and start the service. A data set opens only in its registered version.

### 9.4 Updates

![Figure 7](figures/d-update.jpg)

*Figure 7　Update and rollback. Install the new version alongside the old one and run the version named in the registry. Roll back on failure.*

Sign the update index with RSA-3072 / SHA-256 and list a hash for each file. Fetch a full package or a delta verified against the installed version. Write the state machine to `updates/`, recording each step before doing it: `DOWNLOADING → VERIFIED → APPLYING → READY → WAITING_IDLE → BACKING_UP → BACKED_UP → MIGRATING → MIGRATED → VERIFYING_START → ACTIVATING → COMPLETE`. Failure leads to `ROLLED_BACK`. An indeterminate state stops at `RECOVERY_REQUIRED` for the recovery assistant. Install the new version in `versions/<version>/app` and have `current.json` point to it. Switch only after the new version passes a startup self-check with synthetic data. Success also requires reading real data after the switch. The program drive needs room for the new program, one copy of the data, and 1 GiB. The data drive needs room for two copies of the data and 1 GiB. Backups and replaced data remain until removed.

### 9.5 Installation, Uninstallation, and Reinstallation

Install only the application, with data in a separate folder. Uninstall only the application and list the data locations. On reinstall, rename and set aside the previous update records. If its own data folder is absent and the last one still exists, reuse it without creating an empty one. A data identity mismatch (corruption or a different schema version) prevents opening and does not replace the data with an empty dataset.

**The vector component** is packaged separately (`tools/vector_package.py`). Chroma, ONNX Runtime, and gRPC are taken out of the main program into `Memorive-vectors`, which the user extracts beside `Memorive.exe`. The main program carries the hash of every file in that folder and loads it only when all of them match at startup (`documents/processing/vector_component.py`), because it holds native libraries that must come from the same build. When it is missing or does not match, new tasks run as if 02 were off, and the saved switch, models, and earlier index stay untouched. Research retrieval reads `chunk_vectors.sqlite3` without it, so existing vectors keep working. The folder stands outside the version directory, so updates and uninstallation can verify the program files without it.

The help PDFs are not in the installer. The web and Markdown help ships with the program, and the PDF buttons open the GitHub project page.

### 9.6 Tasks and Messages

Processing, refinement, reporting, literature discovery, and exams are tasks. They can be stopped and reprocessed in **Current Tasks**. A result produces a message. Red and yellow messages require human acknowledgment. A stable locator (`locator.py`) points to the task, step, or output.

**Models not set.** Each Inbox list refresh reads one workflow snapshot. When `configuration_ready` is not true, queued cards that require the workflow and have not yet been dispatched are marked `waiting_for_models` (`documents/inbox/controller.py`). They show **Models not set**, with a “!” by the **Auto Run** switch. Auto Run skips these cards. Dispatched items continue with their dispatch-time workflow. If the snapshot cannot be read, show **Queued** as before and report the error at dispatch.

**Code and tests.** `memorive/desktop/`, `product/desktop/`, `installer/windows/`. `tests/test_desk_assistant_*.py`, `tests/test_update_startup.py`, `tests/test_updates.py`, `tests/test_private_test_state.py`, `tests/test_data_move*.py`, `tests/test_expressions_at_first_start.py`, `tests/test_packaged_modules.py`.

## 10 Shared Platform Layer

All subsystems import `memorive/platform`. It imports no business subsystem. It owns six concerns: storage locations, safe writes, task progress, concurrent writers, records, and data excluded from writes.

### 10.1 Modules

| Module | Responsibility |
|---|---|
| `folders/policy.py` | Logical folder → path, per `contracts/extensions/DesktopFolderManagementPolicy.json`. Names paper folders and files. |
| `folders/places.py` | Locations of files and outputs for a paper task (`MaterialPlaces`), locators |
| `folders/storage.py` | Storage location registry |
| `json_files.py`, `jcs.py`, `hashed_payloads.py` | Canonical JSON, RFC 8785, content-hashed payloads, whole-file writes |
| `jobs/` | Task contracts, SQLite database, state machine, preflight checks |
| `ledger/` | Append-only ledgers, file locks and leases, stale-lock detection |
| `logs/`, `progress.py` | Runtime log, progress events for long steps |
| `language/` | Language for new content |
| `credentials.py`, `sensitive.py` | Credential references, pre-write sensitive data checks |
| `tls.py`, `public_http.py` | Bundled roots, public metadata retrieval |
| `pdf/` | Sole PDF reading entry point |
| `windows_paths.py` | Long paths, actual Windows account folders |
| `program_entry.py` | Command used by other programs to launch Memorive |
| `text_diff.py` | Line-by-line and word-by-word comparison of two texts |
| `pickle_compat.py` | Resolves current class locations for pickles from older tasks |

### 10.2 Data Folder Layout

![Figure 8](figures/d-place.jpg)

*Figure 8　The primary drive holds the application and data. Paper outputs can be on other drives. Changing the data location moves the whole data folder.*

```text
<program>/  versions/<version>/app   current.json   updates/   data-moves.json
<data>/
  .memorive-update.lock            Shared lock on the data
  data-owner.json                  The installation this data belongs to
  …/profile/
    README.md  AGENTS.md           Guide for people (interface language) and for agents (English), rewritten at each start
    projects/[P-…] Project name/   One research project: material, chats and answers, knowledge, memories, and work memory
    library/sessions/[S-…] Title/  Imported AI conversations. library/locations.json holds storage locations
    library/card_versions/<hash>/   Card versions and entries of one paper (3.7)
    global/  ledger/               Memories shared by all projects and a log of items forgotten (no original text)
    index/                         Index of which file holds each record, rebuilt at each start
    inbox/  inbox_source/          Kept originals, registrations, staged batches
    core_jobs/<task>/              One folder per paper task
      core_checkpoint.json         The last node completed
      core_stages/                 Seeds and intermediate results passed between nodes
      model_calls/                 This task's model calls; ocr_pages/ holds the pages already read
      artifacts/[paper ID] Title/  Outputs, one flat folder per paper, file names prefixed with [kind]
    core_jobs/storage.sqlite3      Register of storage locations
    core_jobs/literature_review.sqlite3   State, reports, and comments of the two reviews
    core_runtime/                  sandbox document area, ops logs and cache, vector-store
    core_task_controls/            Overrides and pause points for the current task
    service/business.sqlite3       Task database; the endpoint file sits beside it
    settings/  ui/  model_validation/  task_scheduler/
    workspace/research_workspace/  Research database and research vectors
    workspace/research/            Research runs, earlier research opportunity ledger, report times
    expression_packs/  browser_companion/
```

Use only directories listed by policy. Reject unknown logical names and paths outside the data root. The deletion policy is `NEVER_AUTOMATIC`. Leave `SETTINGS` and `UI_STATE` intact when reorganizing folders. A paper ID uses a verified surname and year when available. Otherwise use `DOC_` plus the first 16 characters of the source SHA-256. **Resolve each location in one place.** Tests detect other callers that construct paths themselves.

| Query | Owner |
|---|---|
| Application, data, and portable data locations | `product/desktop/active_place.py` (the installer and update assistant apply the same rules in C#) |
| Logical folder | `ProfileFolderManager.path_for` |
| Task files and outputs | `MaterialPlaces` |
| Current location of a research material file | `memorive/research/workspace/material_files.py` |

**Files are the source of truth.** `DATA_FILES.md` defines the formats. Files are authoritative for projects, chats and answers, knowledge, memories, work memory, imported conversations, storage locations, and comments on reviews. The database indexes them. Append-only `.jsonl` has one record per line, with the last line for an ID taking precedence. Markdown uses one file per record, with one `key: JSON value` entry on each initial line. Directory names take the form `[kind-xxxx] title`. The brackets contain a short prefix of the ID hash; the full ID appears in the file. Renaming an item keeps its directory name. Write files before the database. Write the records changed by a transaction to files first and roll back the whole transaction if that write fails. At startup, bring the database up to date from newer files, export newer database records, and rebuild the catalog. Rewrite files only to erase forgotten content from every matching line. Record its ID, time, and reason in `ledger/redactions.jsonl`. Settings, jobs, runtime state, and recomputable data stay outside this file store.

### 10.3 Locators, Storage Locations, and Data Moves

Records identify outputs by `core-artifact:<task>:<path within the outputs>` and store no absolute path. `product_file` resolves the locator and returns empty if the path escapes the output directory. Citations therefore still open after moving a paper to another drive or moving the data folder.

**Storage locations** follow the model of game-library directories. The registry has five tables: `locations` (ID, name, path, and whether it was removed from the list), `choices` (default and Inbox selection), `papers` (intended destination), `products` (job → paper, location, and bytes), and `cleanups` (old locations to clean). Only the service writes. The window, Agent, and uninstaller page read it. Use a rollback journal. Commits change the file timestamp, which tells readers whether to reload. Each location holds an ID in `memorive-storage.json`. Treat a mismatched ID as offline. **Never fall back to writing another copy on the main drive.**

Move a paper only when all its jobs are idle and at least one succeeded. Copy each file under a temporary `.moving` name and reread it to verify its SHA-256. Switch all of the paper's jobs in one registry transaction, then remove old files that match the new files byte for byte. Keep at least 64 MiB free at each location. At every point, the registry points to a complete copy even if power fails. Processing always runs on the main drive. Cards, vectors, and research text stay there when the files are on another drive, so retrieval and answers still work offline.

**Keep one copy of the original.** The Inbox, working copy, and products of each job each have a name for the original. On one NTFS volume these are hard links to the same file (`documents/storage/files.py`, function `keep_one`). Copy only if a link cannot be created, such as across volumes, on a file system without hard links, or when there are too many names. Mark the file read-only because saving through any name changes them all. When the products live at another location, remove matching originals, working copies, and page layouts from the main drive. Fetch them again when a job for the paper starts, reusing the conversion and avoiding a second charge (`copies.py`). **Storage locations** → **Merge duplicate originals** (`storage.merge_originals`, run on the move worker) handles existing copies. For each paper, replace same-volume copies with the matching SHA-256 by links to one file. Skip papers in active jobs and leave files that are open elsewhere or on a volume without hard-link support. Count each case so the user can run it again. After a paper is moved across volumes, merge its same-volume duplicates once automatically.

**Change its place** (`product/desktop/data_move/`) moves the entire data set: `REQUESTED → COPYING → COPIED → SWITCHING → SWITCHED`, with `UNDOING` on failure. The window process stops the service and Agents, waits for all processes with the data open to exit, and takes an exclusive data lock. The old location is authoritative before `SWITCHING` and the new one from `SWITCHED`. Switching rewrites several whole records idempotently. On the next start, complete a pending `SWITCHING` or `UNDOING`, or return to `COPIED` if it cannot finish. If the program does not appear at the new location within 180 seconds, it can go back. Retain the old data under a new name.

### 10.4 File Writes and Hashes

| Mechanism | Use |
|---|---|
| `canonical_json_bytes` | Sorted keys, compact UTF-8. Rejects NaN and infinity. Used for settings, snapshots, exams, and IPC. |
| `write_json_atomic` | Write `.<uuid>.tmp` in the same directory, fsync, then `os.replace`. Readers never see a partial file. |
| `jcs.py` | RFC 8785, UTF-16 key order, I-JSON numeric bounds. Used for research and contract records. Cannot be replaced with `sort_keys=True`. |
| `make_hashed_payload` | Payload carries a typed content hash. IDs derive from identity payloads. Identical content yields identical IDs. |
| SQLite | Writes use `BEGIN IMMEDIATE`. The task database uses `synchronous=FULL` and WAL. The research database uses WAL and a 15-second busy timeout. Read transactions do not reserve writes. |
| Append-only files | Call records and send receipts use exclusive creation (`x`). Each exam score and work memory version gets a new file. |

The general research table is `objects(kind, id, project, body, revision, updated)`. `put(expected=)` uses optimistic locking and returns `REVISION_CONFLICT` on conflict. Other tables include append-only `events` and excerpt table `chunks`. Public events record type, status, and revision without body text. Material in temporary conversations produces no events.

### 10.5 Task Database and State Machine

`DurableJobStore` has five tables: `jobs` (whole JSON with version), `events` (contiguous global sequence), `idempotency` (namespace + key → payload hash and result), `outbox` (external effect `PENDING → IN_FLIGHT → SUCCEEDED / FAILED`), and `metadata`.

- **Idempotency.** Repeating a key with the same payload hash returns the original result. A different hash raises `IdempotencyConflict`.
- **Optimistic locking.** A task change requires `expected_version`. A mismatch raises `VersionConflict`.
- **Events and tasks share a transaction.** Sequences must be contiguous. `integrity_report` checks SQLite integrity, sequence continuity, and row-to-payload consistency.
- **Keys cannot be written.** Reject payloads with field names resembling `api_key`, `password`, `token`, or `secret`.

![Figure 9](figures/d-states.jpg)

*Figure 9　Task states. Green means complete and ochre marks stopping and recovery. The table lists every allowed transition. Reject all others.*

| From | To |
|---|---|
| `CREATED` | `PREFLIGHT` |
| `PREFLIGHT` | `QUEUED`, `BLOCKED_BEFORE_START` |
| `QUEUED` | `RUNNING`, `CANCEL_REQUESTED` |
| `RUNNING` | `PAUSE_REQUESTED`, `CANCEL_REQUESTED`, `RECOVERY_REQUIRED`, `SUCCEEDED`, `FAILED` |
| `PAUSE_REQUESTED` | `PAUSED`, `CANCEL_REQUESTED`, `FAILED` |
| `PAUSED` | `RESUME_REQUESTED`, `CANCEL_REQUESTED` |
| `RESUME_REQUESTED` | `RUNNING`, `RECOVERY_REQUIRED`, `FAILED` |
| `CANCEL_REQUESTED` | `CANCELLED`, `FAILED` |
| `RECOVERY_REQUIRED` → `RECOVERING` | `RUNNING`, `PAUSED`, `FAILED` |

`PREFLIGHT` checks the capability snapshot for required versus optional capabilities, their presence, and suitability. Missing a requirement blocks the task before starting, with no charge.

Classify a stopped task folder (`recovery_classification`) in priority order: discontinuous event sequence → `CORRUPT_EVENT_LOG`. Lease absent or released → no recovery needed. Lease from another computer or process identity unknown → `BLOCKED_IDENTITY_UNKNOWN`. Same process still alive → `ACTIVE_WRITER_PRESENT`. Lease not expired → wait. Ledger prefix hash differs from the lease → `BLOCKED_METADATA_DRIFT`. Only after ruling out all of these → `RECOVERABLE_STALE`.

### 10.6 Checkpoint Resume

A **checkpoint** is a node prefix in `core_checkpoint.json`. Extend it only by one node in topological order. A non-prefix read raises `Core_CHECKPOINT_NON_PREFIX`. A node writes its outputs, validates them, and registers bindings before advancing the checkpoint. A crash during a node therefore reruns only that node.

**Reprocessing** creates a successor task and leaves the old task unchanged. Copy the seeds needed for the prefix, verifying each hash before and after copying.

| Resume from | Copy |
|---|---|
| 01 | Previously read pages, reused only if source, image, prompt, and model all match |
| 04 | `03_card_seed` and its binding |
| 05 | Cross-check receipt from 04 and its Card, with no second charge for the check |
| 06 | `05_admitted_card` |
| 07 onward | `06_context_pack`, then `07_analysis` and `08_judgment` for later steps |

**Vectors** for the whole paper are computed before writing, with a durable checkpoint recorded before the write. If Chroma cannot open, move its whole database aside and rebuild it from `chunk_vectors.sqlite3` and the chunks. **Model calls** avoid duplicate charges. If the `pre` record fails to reach disk, do not send. Once sent, a missing `post` means the call may have been charged. Cloud calls stay `UNCERTAIN` until the user acts. A local call counts as failed and can restart immediately.

Pausing and cancellation are cooperative. Check `execution_checkpoint` between nodes and before every model call. Local generation in progress can be interrupted. Wait for cloud calls to return.

### 10.7 Processes and Locks

The window, service, each Agent, and each plugin run as independent processes, opening the same dataset concurrently.

| Resource | Mechanism | On conflict |
|---|---|---|
| Dataset | Shared read handle on `.memorive-update.lock`, held for the lifetime of every process. Updates and moves require exclusive access. | Wait or give up if exclusive access is unavailable. While held exclusively, new processes return `UPDATE_MAINTENANCE_IN_PROGRESS`. |
| One window per dataset | `desktop.instance.lock` and activation queue | Second launch queues the target and exits |
| One writer per file | Nonblocking byte lock `KernelFileLock`. Ledgers also have a lease (host, PID, start time, heartbeat, ledger prefix hash). | `ConcurrentWriterError` |
| Log appends and cleanup | First-byte interprocess lock on `<log>.lock` | Wait |
| Research and task databases | SQLite and optimistic versioning | `REVISION_CONFLICT`, `VersionConflict` |
| Model quota | Queue rows in `categories.sqlite3` and `cli_resources.sqlite3` | Queue |
| Exam | `worker.lock` | `WORKFLOW_EXAM_ALREADY_RUNNING` |

Process identity combines PID and start time to detect PID reuse. A host hash distinguishes hosts with the same name, so another machine's lease on a shared drive is never cleared by mistake.

### 10.8 Logs, Progress, and Diagnostics

**Runtime log.** Each line of `log.txt` is JSON with time, module, event, level (`progress` for people, `detail` for AI diagnostics), and type (`event`, `accounting`, or `reason`). Only `_append` writes it, in append mode. Report `AppendOnlyViolation` if the file shrank after writing. Errors must include `step` and `error`. Billing records have eight fields for ledger aggregation. Reason records are limited to verification, spot checks, rollback, lifecycle, and execution-mode changes. Retention is 7, 30, or 90 days. Remove only event and reason records, retaining billing lines and lines with unreadable timestamps. Clean the service's per-start output files and window startup logs at the same time.

**Progress** is bounded, out-of-band observation. Failure does not affect the task. The task opens a session, and nodes report fixed phases and units (pages, chunks, items, rounds, lines, and so on). The plan hash and total cannot change midway, and the completed count only increases. The window reads progress back from the task record.

**Diagnostic packages** remove keys and personal paths. Reject generation if prohibited content remains.

### 10.9 Language

`freeze()` sets the output language before queuing and carries it with the task. Card, Analysis, and review reports always use the source language. Other outputs use this precedence: explicit parameter > complete imperative in the current utterance ("answer in English", excluding quotes, code, block quotes, and contradictory instructions) > UI language. The result is a verifiable record of the selection method, settings revision, and fixed model instruction. Source text, titles, quotes, numbers, units, DOIs, and evidence IDs are never translated. For a non-Chinese source, reject outputs before writing if the model or template added Chinese characters. Characters present in the source are allowed.

### 10.10 Credentials and Sensitive Content

Keys are in Windows Credential Manager. Settings store only `REF:windows:<name>`. Resolve immediately before sending and clear immediately after use. `scan_sensitive` checks settings, snapshots, and results recursively before disk writes. Raise an error for key-like field names, values resembling `sk-…`, GitHub tokens, or private key blocks. Redaction alone is insufficient. Settings exports, diagnostic packages, logs, and receipts contain no keys.

### 10.11 Network

Public metadata (bibliography) uses `public_http` with fixed addresses and no credentials. It calls the system `curl.exe` and uses the user's proxy choice. Root certificates combine the bundled Mozilla set, pinned by SHA-256 and checked at build time, with system certificates. The bundle is never installed in the system. The Agent and plugin channels use no network. Citation links only wait on `127.0.0.1` for clicks on this computer.

### 10.12 Opening PDFs

`open_pdf(path or bytes)` is the only read-only PDF entry point: page count, metadata, XMP, text, lines, blocks and coordinates, page boxes, and rendering. It returns plain data, and PDFium objects stay in this folder, so the library can be replaced in full. PDFium is not thread-safe. The lock covers one operation only and is released while waiting for vision. Password-protected files return only `locked` and raise an error on read. See [3.2](#32-conversion-cleaning-chunking-and-embedding) for glyph resolution. Tables are in `glyphs.py` and `old_font_tables.py`. Never match on titles, numeric values, or page coordinates.

**Code and tests.** `memorive/platform/`. `tests/test_material_places.py`, `tests/test_storage_locations.py`, `tests/test_storage_moves.py`, `tests/test_data_move*.py`, `tests/test_jobs.py`, `tests/modules/run_ledger/`, `tests/modules/runtime_log/`, `tests/test_pdf_reading.py`, `tests/modules/document_processing/test_pdfium_glyphs.py`.

## 11 Agent Integration

Direction (November 2026): a long-term memory store and supplemental knowledge base for Agent tools. Three guarantees for Agent clients: citations open the source, records identify who wrote them and on what basis, and erroneous edits can be reversed.

![Figure 10](figures/d-agent.jpg)

*Figure 10　Two directions: Agent clients search material and resume each other's work, and Research Chat hands work off to Agent clients.*

### 11.1 Channels

| Channel | Initiator | Command | Authorization |
|---|---|---|---|
| Access (MCP) | Agent | `Memorive.exe --memo-agent --client <id> --mcp` | Per client grant |
| Single call | Script, SDK | As above with `--call <method>`. Arguments go through stdin. | Per client grant |
| Full access | Agent | Omit `--client` | All projects. Retrieval can use models per application settings. |
| Plugin | Obsidian, Zotero | `--connector-serve` | Per connection ([Chapter 12](#12-external-integrations)) |
| Hand off to agent | Research Chat | CLI Agent uses the [Chapter 7](#7-model-calls) gateway. Desktop applications use a folder. | Per conversation |

No key, and the access itself opens no port. Processes under the same user on the same computer need no network. `memo.capabilities` describes the trust boundary as `local_same_os_user`. Authorization enforces policy and cannot stop a program under the same user from reading the data folder directly.

The configuration contains only the program and client ID, with no data path. The packaged application finds the current data itself (`own_workspace`). Translate a path in an older configuration through the move records (`workspace_now`). The program path is the fixed entry point created during installation, so an update needs no configuration change. TOML, JSON, and YAML express the same command. Tests read each format back with its parser.

**Connecting and disconnecting** (`agent_connect.py`). The switch in **Agent Access** and `--agent-connect <id>` run the same code. It turns on an access, adds Memorive to the Agent's MCP servers, and installs the Skill. If any step fails, it goes back to off. An Agent with a command line is added by its own `mcp add`. Otherwise its config file is changed: back it up first, touch only the memorive entry, and read the result back in its own format. If it does not read back as meant, do not write it. Memorive finds command lines and also the desktop versions of Codex, Claude, DeepSeek Harness, and Antigravity. Claude Desktop has its own row. It has no Skills folder, so no Skill is installed.

**Whether it is connected is up to the host** (`client_receipts.py`). A switch that is on only says the configuration is in place. After an Agent starts Memorive, the server checks what the access may do and opens one original excerpt it may read, then keeps the result as a receipt. The dot follows the receipt: waiting, no material, evidence read, no permission, or not opened. Turning the switch off and on starts over.

### 11.2 Protocol

Newline-delimited JSON-RPC 2.0 in UTF-8, at most 4 MiB per line. Supported versions are `2024-11-05`, `2025-03-26`, `2025-06-18`, and `2025-11-25`. Reply with the latest version for other requests. A call before `initialize` completes returns `INITIALIZE_FIRST`. Tool names render `memo.search` as `memo_search`. Each tool supplies a JSON schema (`additionalProperties: false`) and read-only, destructive, and open-world annotations. With work-memory permission, `initialize` returns additional instructions on when to use it. An Agent starts with `memo.capabilities`. With `view: start` it returns a short guide and the visible projects. Without arguments it returns all methods, the permissions, what is missing and where to grant it, and the answer style the user chose (`answer_style`, read on each call). The full guide for Agents ships with the program as `integrations/developer/MEMORIVE_AGENT.md`.

Return application errors in the tool result's `isError` and protocol errors in JSON-RPC `error`. Both return codes only, without messages that could contain paths or body text. Single-call exit codes are 0, 1, 2, and 130. The process starts and stops with the Agent and holds the shared data lock. Updates and moves wait for it to exit.

### 11.3 Authorization

The `developer_client` grant records its name, Agent identity, enabled state, projects (`["*"]` for all, or at most 100), connections, permissions, and grants of Zotero private notes. Ten permissions are checked by method:

| Permission | Method |
|---|---|
| `read` | `projects`, `connections`, `search`, `read_evidence`, `paper_search`, `card_entries`, `read_card_entry`, `read_entry_evidence`, `check_sentence`, `paper_notes`, `judgment_history`, `search_preferences`, `search_preferences_preview`, `prepare_tension`, `skill_context`, `outputs`, `job_status`, `job_lookup`. `capabilities` needs no permission |
| `events` | `events` |
| `work` | `work_list`, `work_resume`, `work_update`, `work_search` |
| `draft` | `submit_draft`, `skill_answer`, `card_draft_submit`, `card_draft_status` |
| `import` | `import_preview`, `import_commit` |
| `export` / `writeback` | `export` / `writeback_prepare`, `writeback_ack` |
| `automation` (submission also requires `model`) | `job_submit`, `job_cancel` |
| `preferences` | `search_preferences_apply`, `search_preferences_undo` |

![Figure 11](figures/d-call.jpg)

*Figure 11　Checks for a single call. Stop at the first failed check and return its code.*

Check each call in a fixed order: parameter schema → existing, enabled access (`CLIENT_DISABLED_OR_UNKNOWN`) → permission (`CLIENT_SCOPE_DENIED:<permission>`) → project (`CLIENT_PROJECT_DENIED`) → connection, whose project must also be allowed (`CLIENT_CONNECTION_DENIED`) → treat all temporary-chat material as absent. Disabling access takes effect immediately, with no change to the Agent configuration. An Agent that reconnects with disabled access sees one tool explaining where to enable it.

Task submission has two additional gates: global **Allow automated job submissions** (on by default, queue 1–100, default 20) and the grant's `model` permission. The task records the grant revision and rechecks it before execution. A revision change blocks execution (`CLIENT_GRANT_CHANGED`). A client can inspect and cancel only the tasks it submitted.

**Resuming a job** (`task_progress.py`). `job_status` tells where a job stands (waiting for the desktop to open, queued, running, the step it failed at, card saved but not registered, and others) and what may come next. When no answer to a submission comes back, call `job_lookup` with the same `request_id`. It returns the job if accepted, the code if refused, and unknown if nothing was kept. Sending the same request again is taken once. After a desktop restart, processing jobs that were being handed over are queued again. Questions and retries of a failed step do not restart by themselves, because they would call a model again.

Without `model` permission, `memo.search` calls no model, including local models. It waits for no bibliography service and sends the question to no embedding service. With `model` permission, it follows the project's retrieval settings and uses their models when vector search or semantic scoring is on. `memo.paper_search`, reading cards, and reading originals always stay on this computer.

**Zotero private notes** (`private_notes.py`). Highlights, comments, and child notes are recognized by their source, not guessed from content. Grants are stored apart, one per Zotero connection, with `read` and `model`. A grant of all projects does not include them. An access without the grant sees nothing: no hits, no counts, nothing by an ID it kept, and no knowledge based on them. Switching a grant off leaves a record, and a later read returns `PRIVATE_NOTES_REVOKED`.

Four presets, with the first as the default for a new access:

| Preset | Permissions |
|---|---|
| Make cards `cards` | `read`, `events`, `import`, `automation`, `model` |
| Read only `read` | `read`, `events` |
| Carry on `continue` | `read`, `events`, `work` |
| Drafts `draft` | `read`, `events`, `draft` |

Accesses from earlier versions keep their permissions. Developer mode edits conversation, Agent, client grant, and automation settings as one document (`research_settings.py`). The document includes each section's revision. Validate everything first, then write in one transaction. An invalid section prevents all writes. Developer mode of Agent Access edits only the client grants and the automation. A grant taken out is deleted on save.

### 11.4 Material Retrieval

| Method | Arguments | Detail |
|---|---|---|
| `memo.projects` | None | List authorized projects only |
| `memo.search` | `project`, `query`, `limit` (default 8, max 24), `artifact_ids` | Same ranker as Research Chat ([4.3](#43-retrieval)) |
| `memo.read_evidence` | `evidence_id`, `project`, `expected_hash` | Reread an excerpt and verify files have not changed. A hash mismatch returns `EVIDENCE_VERSION_CONFLICT`. |
| `memo.paper_search` | `project`, `query`, `paper_limit`, `excerpts_per_paper` | Results by paper: the Card, the layers hit, and excerpts of each. Every excerpt comes with a call that opens it |
| `memo.card_entries`, `memo.read_card_entry` | `project`, `paper_id`, then `card_version_id` and `entry_id` | Entries of the Card version the project holds ([3.7](#37-card-versions-entries-and-notes)), with value, credibility, and anchors as stored |
| `memo.read_entry_evidence` | The same, with `anchor_id` | Find the quote in the project's original: page, table, row, column, and the condition in the caption. `original_read` says whether the original was read this time |
| `memo.check_sentence` | `sentence`, the cited excerpts or `paper_id` | The cell of each number in the sentence, and whether it fits the row, column, and table the sentence names |
| `memo.judgment_history` | `project`, `entry_id` | Reasons and human decisions for each version of a knowledge entry ([4.7](#47-knowledge)) |
| `memo.paper_notes` | `project`, `paper_id` or `query` | Zotero private notes. Needs its own grant |
| `memo.prepare_tension` | Excerpts from at least two papers | List dimensions for comparison without making a judgment |
| `memo.events` | `cursor`, `limit` (max 200) | Changes in authorized projects. Reject a cursor ahead of the stream. |

A result contains body text, title, page or line, `content_hash` and excerpt hash, material layer (original, cleaned, Card, Analysis, confirmed knowledge, note, annotation), a link to open in the source application, layout position, knowledge admission status, and local file path. An Agent with file access can use the path to open the original. The path exposes the Windows username. The methods that read cards and entries give no local path.

A result of `read_evidence` also has `desktop_url`, `http://127.0.0.1:<port>/evidence?…`, with the excerpt ID, project, and hash. The Agent puts it on the page number. On a click, the desktop window checks the hash before showing the passage. If the window is closed, the listener of the packaged program opens it first ([2.2](#22-processes-and-channels)).

**Checking one sentence** (`sentence_check.py`) compares words only. Read the excerpts the sentence cites first, then the paper's text in the project. When a number stands in several places, narrow them by the cited excerpts, the row named, the column named, and conditions in other tables' captions, in that order. If more than one place remains, list them all as candidates. If no table has the number, see whether it is the difference of two cells. The same code serves Agents and both plugins.

Rereading is a separate tool so an Agent verifies a number against the original before writing it, without relying on recall of the search. Searching by paper and reading originals use no model, for on-demand, fast, local lookup. Lexical retrieval with the Agent's own translation of terms into English suffices.

### 11.5 Five Writeback Paths

| Input | Result | Confirmation |
|---|---|---|
| Knowledge draft | `review_pending` draft with 1–24 excerpts, with an optional reason | Human |
| Card (`card_draft_submit`) | A Card version of the paper, unchecked and not current ([3.7](#37-card-versions-entries-and-notes)) | Human adopts it |
| Research answer (`skill_answer`) | New answer in the conversation | Human adoption |
| Import | Preview → commit by preview hash. A file change requires a fresh preview. | Authorization suffices |
| Note writeback | Return the complete text first. The host writes it and acknowledges with a hash. | Authorization suffices. Modifies only the owned section. |

None can approve knowledge or change the current Card. Processing a paper is a job ([11.3](#113-authorization)), and its Card follows [Chapter 3](#3-paper-processing).

**The first card** (`desktop/settings/first_card.py`). When no model is set for the card step, an Agent may, with the user's agreement, run `Memorive.exe --memo-agent --setup-card-cli` on this computer. It registers `gpt-5.6-luna` of the signed-in Codex and binds it to 03 only after verification. An existing model is left alone. If 04 has no review model, it is turned off. A blue message then says which model is used and whether 04 was turned off. The settings page stays in the user's mode.

### 11.6 Project Work Memory (Beta)

One Agent records progress, suspicions, and human decisions so another Agent can resume on another day. Four methods, a separate permission, no model calls. The window, Research Chat, and its memory cannot access work memory, and vice versa.

| Object | Fields | ID |
|---|---|---|
| `work` (`MemoWork-v1`) | Name ≤160, status `active / paused / done`, next step ≤1000 | `work_` + 12 characters |
| `work_record` (`MemoWorkRecord-v1`) | Type, body ≤4000, provenance ≤2000, excerpts ≤24, convention scope | `<work>-r<n>` |
| `work_version` (`MemoWorkVersion-v1`) | Saved content, author, and time of either preceding object | `<id>-v<version>`, immutable after writing |

Six record types: `progress`, `assessment`, `decision`, `discussion`, `convention`, and `lesson`. A `convention` requires `applies`: `conversation`, `action` (specify the action it precedes), or `always`. The program sets the author to the client grant. The Agent cannot set it. Excerpt references store the ID, title, pages and lines, and `content_hash` for later reread by hash.

- **List** (`work_list`): default to `active` and `paused`. Return only the count for `done`. Sort by status and first-written time.
- **Resume** (`work_resume`): pack records newest first by first-written order, up to 16,000 characters (estimated against around 25,000 tokens an Agent receives at once). Page older records with `before`. Also return `conversation` and `always` conventions. For `action` conventions, return only a reminder to check before merging, pushing, deleting, or publishing. `versions_of` lists the full history of a record.
- **Write** (`work_update`): up to 20 records, all or none. Edits require the `version` read earlier. A mismatch raises `WORK_VERSION_CONFLICT` or `RECORD_VERSION_CONFLICT`. Unchanged content creates no version.
- **Search** (`work_search`). Use the tokenization and BM25 from [4.3](#43-retrieval). Drop hits that match less than one tenth of the query terms so a coincidental word in a long query does not qualify. Break score ties by initial write order. `before_action` returns all `action` conventions in relevance order without truncation.

| Failure mode | Rule |
|---|---|
| Treating guesses as decisions | The program sets the author. Decisions, discussions, and conventions require the user's exact words as provenance. |
| Replacing a correct record with an incorrect one | Retain every earlier version for comparison or restoration. |
| Treating frequency as importance | Order by first-written time only. Reads, edits, and mentions do not move a record forward. |
| Filling context with months of records | Scope to one work item and limit page length. |
| Unreviewed items piling up | No confirmation queue. Never mark a record "confirmed." Confirmed conclusions belong in knowledge. |
| Repeating conventions until nobody reads them | Three applicability timings. Pre-action conventions are returned when that action is imminent. |

Still pending: a UI for people to view and edit, and deletion. Therefore marked beta, with a reminder to keep keys out of records.

### 11.7 Agent Handoff

**Package** (`MemoAgentHandoff-v3`): question, conversation, up to 24 excerpts, language record, style preferences, and a binding. The binding includes the conversation revision, selected-path hash, research topic snapshot, content hash of each material, and memory revision. Hash the whole binding and check it at handoff, open, and return. Any change causes `HANDOFF_VERSION_CHANGED`. Omit conversation messages with invalid citations.

A **CLI Agent** runs an answer task in the background through the [Chapter 7](#7-model-calls) gateway and the [Chapter 4](#4-answering-a-question) checks. A **desktop application** gets a folder with `handoff.json`, `transport.json` (how to return the result), `sources.md`, `materials/` (originals and extracted text with one ID per excerpt), `conversation*.md` (about 80,000 characters each), `START_HERE.md`, and one copy of the Skill under each of `.claude`, `.agents`, `.dsh`, and `.codebuddy` in its `skills` subfolder. `manifest.json` lists the hash of each file. Preparing the package sends nothing and calls no models. The prompt goes to the clipboard. The user pastes and submits it. The answer style is the one at preparation time. Without a grant of private notes, the package leaves out Zotero private notes.

**Return** (`memo.skill_answer`) validates before writing in one transaction. The binding must be valid and the conversation must have no running task. Request IDs are idempotent. A repeat returns the original receipt, and changed content returns `IDEMPOTENCY_CONFLICT`. `coverage` must cover exactly the material handed off. `partial / unread` requires a gap description. Every `claim` must occur in the answer. `source_statement` and `inference` require support. Reread every supporting excerpt by `content_hash` and verify that quotes occur verbatim after whitespace normalization. Body citations `[n]` must be in range. A valid submission becomes a new answer in the conversation with `semantic_support: NOT_ASSESSED`. The program verified provenance. Judgment remains with the user.

### 11.8 memo-research

The bundled Skill offers three commands. `find` lists numbered passages in handoff material by word, `read` retains them all, and `answer --return` checks and returns a draft. Add `[E3: "verbatim quote"]` after each draft sentence, with a quote that includes every number in the sentence. Mark calculations as `[inference E3: …]`. General knowledge has neither a marker nor numbers. Leave gaps in the material unfilled. `answer` rejects a value that no passage reports.

Without Python, use `Memorive.exe --memo-bridge` (bundled Python) or the Skill's C executable `memo_bridge.exe`. Install to the skills folder of any of 8 Agent types (`skill_install.py`). Turning on an Agent's switch in Agent Access installs it, and turning it off moves it to the backups (`agent_connect.py`). Home directory existence indicates whether an Agent is installed. The whole-folder hash identifies the version. Back up the old folder before replacement. Nothing is installed or updated unless the switch is on.

### 11.9 Scripting API

API version `1.9.0`. Methods from `1.0.0` on still work. The schema is in `integrations/developer/api-v1.schema.json`, with Python and JavaScript clients and examples. Same methods and authorization as MCP. Task submission `request_id` is idempotent and consists of 8–96 word characters or hyphens.

### 11.10 Pending Capabilities

Pending: a page to view, edit, and delete work memory, semantic work-record search, use of a verbatim line from Sessions as a record's source, links between confirmed knowledge and work records, untested Agents, Agents in WSL, and standalone use without the desktop app. Timing and design remain open.

**Code and tests.** In `memorive/research/workspace/`: `developer_api.py`, `developer_protocol.py`, `agent_protocol.py`, `agent_entry.py`, `agent_forms.py`, `agent_connect.py`, `work_memory.py`, `handoffs.py`, `agents.py`, `skill_bridge.py`, `skill_contract.py`, `skill_install.py`, `research_settings.py`. `paper_reading.py`, `entry_evidence.py`, `sentence_check.py`, `private_notes.py`, `task_progress.py`, `client_receipts.py`, `evidence_links.py`. `integrations/skills/memo-research/`. `tests/test_agent_workspace.py`, `tests/test_agent_connect.py`, `tests/test_developer_access.py`, `tests/test_card_entry_access.py`, `tests/test_sentence_check.py`, `tests/test_private_notes.py`, `tests/test_task_resume.py`, `tests/test_client_receipts.py`, `tests/test_research_settings.py`, `tests/test_work_memory.py`, `tests/test_memo_research_skill.py`, `tests/test_skill_install.py`.

## 12 External Integrations

### 12.1 Obsidian and Zotero Plugins

A plugin starts `Memorive.exe --memo-agent --connector-serve` and uses line-delimited JSON, up to 8 MiB per line. Exit after 20 seconds without a call to avoid blocking an update or move. Each call includes a connection ID. The previews, tasks, actions, and conversations it references must belong to that connection. Temporary conversations are excluded. One `connector.view` returns all data needed by a panel. Omit long fields and return only timestamps for unchanged parts.

Adding takes two steps. `preview` lists new, changed, unchanged, and unavailable items with reasons. `commit` indexes by preview hash and can resume from a checkpoint. A paper's file, bibliography, annotations, and notes are separate materials with types. Each file is at most 24 MB and uses `.pdf`, `.md`, or `.txt`. If an added item changes, the plugin signals a reread. Deleted items no longer appear in search. Retrieval stays local.

**Processing several papers** (`batch_processing.py`, under **Connections & sync**) has a preview and a commit. The preview only reads. For each paper it says whether an existing Card is kept, processing is under way, something is missing, or it can run, and where the model of each step is. The commit carries the preview's hash and is refused if the workflow or its models changed (`BATCH_PLAN_CHANGED`). It queues only the ticked papers that can still run, and the same commit again queues nothing more. At most 200 papers at a time.

**Check the numbers** in the panel is the sentence check of [11.4](#114-material-retrieval). A knowledge draft takes only the sources cited by the selected sentences and records which version of which answer it came from.

Writeback replaces only the section owned by Memorive. Markdown surrounds it with markers. Zotero's editor strips comments, so use a visible divider line. Save a separate copy if the user edited the managed section. The plugins have no network access or keys. Their main risks are corrupting a user's note and exposing content beyond the allowed scope. The rules address those two risks.

**Keep originals in Zotero and Obsidian.** A PDF added through a plugin records `held_elsewhere` with the app, item, path, SHA-256, and size (`documents/storage/external.py`). The Inbox takes a working copy as usual. After success, remove that copy and the `[PDF]` from the outputs. The file in the host is the original, while text, Card, and Analysis stay in Memorive. The Library and Inbox preview use the record to find the original. The three states are present, absent (**Original missing**, only the saved text is available), or a fingerprint mismatch (**Source changed**, the user decides whether to reprocess). If a Zotero attachment is renamed or moved, look it up again by item through `desktop_connections.py`. Obsidian uses the path alone. Reprocessing a Zotero attachment creates a separate paper for the new version, keeping the old paper and Card.

**Code and tests.** `connections.py`, `batch_processing.py`, `companion.py`, `connected_notes.py`, `companion_setup.py`, `integrations/`. `tests/test_batch_processing.py`, `tests/test_companion.py`, `tests/test_companion_plugins.py`, `tests/test_companion_setup.py`.

### 12.2 Browser Extension

See [6.2](#62-recording) for recording. Recorded JSON first goes into the browser Downloads folder. The desktop application claims it by identity receipt, imports it, and moves it away. Page markers use factual information compiled by AI Chat Exporter (Covai Labs, AGPL-3.0) and AiMsgExport (QingJ, MIT). No code was copied.

**Code and tests.** `memorive/sessions/companion/`. `tests/test_browser_capture_*.py`.

## 13 Boundaries

### 13.1 Outbound Requests

See [User Guide 11.3](manual.md#113-privacy-what-is-sent-and-to-whom) for the data and recipients at each step. Record every outbound request with its recipient, model, and byte count, leaving out the body. Local models connect only to `127.0.0.1` / `::1`. Local retrieval sends nothing, makes no DOI lookup, and does no cloud reranking. Mask sensitive content before refinement and in error messages.

### 13.2 Backup and Recovery

There is no scheduled backup. Exit and copy the data folder and each storage location to back them up. Restore by putting them back. Keys are excluded. This works because the data is self-contained, paths have one resolver, products use locators, and registries stay in their own databases. Copying while the app runs can omit files next to its locks and leave a restore the service refuses to open.

Before the first export after an upgrade from an older version, use `VACUUM INTO` to copy the entire research database to `research_workspace_v1.before-files.sqlite3`. Preserve it as a backup. A corrupt database is retained under the name `research_workspace_v1.damaged-<n>.sqlite3` at rebuild. A forget transaction updates the same record in these retained databases to its post-transaction form and compacts them. Each startup reports copies that cannot be opened so the user can delete them.

### 13.3 Known Limitations

- Windows 10 22H2 and Windows 11 only. The installer has no code signature.
- Recognition, answers, and citations can all be wrong. Verify important numbers in the original.
- Chinese answers cannot be checked verbatim against English sources. Only numbers and units are checked, and any mismatch is marked **Needs review**.
- Long papers are reviewed in segments. Cross-segment relationships depend on another comparison round and can be missed.
- The program cannot see a relay substituting a model under the same name.
- The upgrade to 3.00 was tried with four real papers processed by v2.00, not with a larger library.
- In Cards of v2.x, the anchors of the research question, main findings, conclusion, object of study, comparisons, and some of the methods have no quote. `memo.read_entry_evidence` returns `no_quote` for them. Making the Card again adds the quotes.
- Every update uses space for an additional copy of the data, which requires manual cleanup.
- Agent side: no user-facing work memory UI. Search of work records is lexical. The sentence check compares words only. It cannot read a caption whose "Table 2" stands on a line of its own with the title on the next.
- The condition check of comparisons misses conditions stated only in the text, tables without a number, and conditions that the Card and the caption name differently. Compare important numbers with the original even when nothing is flagged.

## Appendix A　Data Sources and Licenses

| Content | Source |
|---|---|
| Bibliography and metadata | Public APIs of Crossref, OpenAlex, and arXiv |
| PDF rendering and text extraction | PDFium, pypdfium2 (BSD-3-Clause / Apache-2.0) |
| Document conversion | markitdown, Marker (optional, separate install), first-party PDFium layout code |
| In-app PDF preview | PDF.js (Apache-2.0) |

The main application is MIT-licensed as of v2.00. The desktop assistant, expressions, and character images are outside the code license. See `ASSET_NOTICE.md`. Memorive-PDF is a separate AGPL-3.0-only program. For full third-party licenses, see `THIRD_PARTY_NOTICES.md`.

## Appendix B　Terminology Map

| UI terminology | Code name | Location |
|---|---|---|
| 01–09, **Data analysis**, **Logic review** | `01_DOCUMENT_INGEST` … `09_HUMAN_FINAL`, `E2_DATA_REVIEW`, `E2_LOGIC_REVIEW` | `documents/workflow/contracts.py` |
| Converted original, cleaned document | RawMD, CleanMD | `document_convert_convert.py`, `document_clean_clean.py` |
| Chunk / excerpt | chunk / excerpt (`evidence_id`) | `documents/processing` / `research/workspace/evidence.py` |
| Card entry, card version | entry, card version | `documents/card_distillation/entries.py`, `documents/library/card_versions.py` |
| Note beside an entry | entry note | `research/workspace/entry_notes.py` |
| Knowledge draft | feedback | `research/knowledge_feedback` |
| **Access** | developer client | `developer_api.py` |
| Work, work record | work, work_record | `work_memory.py` |
| Connection | connection | `connections.py` |
| **Storage location** | location | `platform/folders/storage.py` |
| Confidence | `verified`, `anchor_uncertain`, `flagged`, `unknown` | `card_review/grading.py` |
| Workflow mapping | workflow mapping | `desktop/settings` |
