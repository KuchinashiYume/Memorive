# Developing Memorive

This guide is for changing the code: where things are, how to run the tests, and which file to open
for a given change. Building the installer is described in [BUILDING.md](BUILDING.md).

## Folders

| Folder | What it holds |
| --- | --- |
| `source/` | The Python code of the desktop app, one package per area under `memorive/` (`desktop`, `documents`, `research`, `sessions`, `models`, `exams`, `platform`). `memorive/desktop/api/` holds `ProductApi`, which receives every call from the window and passes it to the package that owns it; `product_api.py` has the class and `call`, the other files of that folder each hold one group of its window calls. |
| `product/desktop/` | The program itself, around that code. `app.py` is Memorive.exe: which part a start runs (the window, the background service, an agent's command line, an update), and the order in which the window's program starts. The parts of that start: `start_options.py` (command line and folders), `console_start.py` (a start by the test console), `webview_startup.py`, `main_window.py`, `inbox_drop.py` (dropped files), `running_instance.py` (a second start). `desk_assistant/` is the small face on the desktop: `player.py` decides what it shows, `faces.py` and `drawing.py` draw it, `window.py` is its window, `presenter.py` takes what `memorive/desktop/assistant` wants shown. `self_check/` is `app.py --desktop-test-mode`; some of its steps move the mouse. |
| `ui/` | The sources of the window's page. `tools/build_pages.py` builds `product/desktop/bundle_integrated.html` from them; see `ui/README.md`. |
| `tests/` | The tests. Run them with `tests/run_tests.py` (below). |
| `examples/` | Small programs that run one feature without the window. |
| `tools/` | Build, manifest and release tools. |

## The packages and how they fit together

Each package's `__init__.py` says what the package does, how the window or anything else reaches it,
and where its data lives. Read that first: a module that the window never imports may still be
loaded by name, run from the command line or called as a component (see "Code the window does not
start" below).

### How a feature runs

- **Documents**: the inbox (`memorive/documents/inbox`) takes a file → the workflow (`memorive/documents/workflow`) runs
  it through conversion, cleaning and chunking (`memorive/documents/processing`), card extraction
  (`memorive/documents/card_distillation`), card review (`memorive/documents/card_review`, `memorive/documents/card_states`) and analysis
  (`memorive/research/analysis`, `memorive/research/retrieval`) → the library (`memorive/documents/library`) shows the results. The
  current-task page lists the jobs (`CurrentTaskProductController.core_job_rows`); the library gets
  a row for each delivered file from `memorive/documents/library/core_products.py`, which keeps what it
  knows of a job until the job's version changes. Listing opens no product file; once per job version it
  reads the job's own records of how its checks ran (`worker_result.json`, `worker_failure_receipt.json`,
  through `memorive/documents/workflow/outcome.py`). Processing always happens in the
  data; a paper that belongs in another storage location is moved there when none of its jobs is at work
  (`memorive/documents/storage/mover.py`), its copies in the data are cleared, and fetched when a job of
  it starts (`copies.py`).
- **Research Q&A**: the window (`memo.*`) → `memorive/research/workspace` has a chat model write search
  words, finds excerpts (`memorive/research/ranking`), chooses among them and builds the request → the settings service runs the model (`memorive/models/execution`,
  `memorive/models/validation/runner.py`) → the workspace saves the answer, its citations and any
  knowledge draft (`memorive/research/knowledge_feedback/research_ingest.py`).
- **Sessions**: imported or captured conversations (`memorive/sessions`: `controller.py`, `archive/`,
  `companion/`) → refinement (`refinement/`, its model channel `model_channel.py`) → typed items for review.
  The browser extension's setup and connection, and importing what it records, are in
  `memorive/sessions/companion/desktop.py` (`BrowserCompanionDesktop`); `ProductApi` forwards the
  window's calls to it.
- **Exams**: the settings page → `memorive/desktop/settings` (exam jobs and executors) → the exam modules
  loaded by name (`memorive/exams/evaluation`, found with the packs by `memorive/exams/resources.py`)
  → the model request → scoring → score history.
  `WorkflowExams` (`memorive/exams/runner/workflow_exams.py`) plans and runs a node's exam and
  keeps the scores; it holds the model runner and sends the exam's requests through it.
- **Model calls per task**: the work log's task rows (`api/page_events.py`) → `memorive/desktop/work_log/call_counts.py`
  (`JobCallCounts` reads the call ledger, the tasks' own call files, the settings' checks and the exams, and
  counts one call once). Nothing shows costs or token totals; the call ledger and price evidence are kept
  (`memorive/models/calls/ledger.py`, `memorive/models/pricing.py`).
- **Discovery and reports**: the window (`research.*`, `ai.*`, `home.*`)
  or a schedule → `memorive/research` (`runtime.py` runs discovery and reports, `briefing/` the AI
  briefing, `home.py` the home page summary) with
  `memorive/research/discovery`, `memorive/research/recommendations`, `memorive/research/reports` and
  `memorive/research/opportunities` (`facts.py` the fact sheets of processed papers; `runs.py` reads the
  opportunity ledger that earlier versions wrote, for the weekly report). Messages and current-task requests about a research run are answered by
  its `routes.py`. The runtime reaches the rest of the app only through the `ResearchHost` that
  `ProductApi` builds (`host.py`): the settings service, library, messages, work log and window events.

Calls go from the window side towards the business packages, from those to model execution and
transport (`memorive/models`, `memorive/desktop/settings`), and from all of them to
the shared basics (`memorive/platform`: jobs, run ledgers, decision records and the rest). A few
places still reach across areas; these are the places to untangle when that code is restructured:

- Lower areas still import parts of `memorive/desktop`:
  - the research workspace's headless model setup (`memorive/research/workspace/headless_models.py`)
    builds the settings controller with `memorive/desktop/service/service_main.py` and
    `memorive/desktop/settings/service_adapter.py`;
  - the inbox (`memorive/documents/inbox/controller.py`) and research reports
    (`memorive/research/reports/models.py`) use `memorive/desktop/current_task/workflow_mapping.py`;
  - the sessions controller (`memorive/sessions/controller/refinement_queue.py` and
    `refinement_tasks.py`) uses the refinement task store `memorive/desktop/current_task/refinement_tasks.py`;
  - the research routes (`memorive/research/routes.py`) use `memorive/desktop/service/locator.py`;
  - the data review health check (`memorive/documents/data_review/health.py`) builds a whole
    `ProductApi` (`memorive/desktop/api/`).
- `memorive/models` reaches up in two places: `memorive/models/gateway/routing_advisory.py` uses the
  exam scoring (`memorive/exams/evaluation/dynamic_routing_advisory.py`), and
  `memorive/models/scheduling.py` takes `CORE_WORKER_CAPACITY` from
  `memorive/documents/workflow/contracts.py`.
- The refinement decision receipts (`memorive/sessions/refinement/decision.py`) take
  `DECISION_STATES` and `validate_typed_refinement_item` from `memorive/research/knowledge_feedback`.
- Several packages keep their own copy of the canonical hashing helpers (`memorive/research/opportunities/canonical.py`, `memorive/research/reports/canonical.py` and others).

### Which area each package belongs to

| Area | Packages |
| --- | --- |
| Desktop: window, service, panels | `memorive/desktop` (`api/` ProductApi, `settings/`, `service/`, `assistant/`, `current_task/`, `messages/`, `work_log/`, `test_console/`, `harness/` an integration harness run by hand, `release_links.py`; its docstring lists each part) |
| Documents | `memorive/documents` (`inbox/`, `processing/` with `registration.py` for paper IDs, `library/`, `registry/` the artifact registry, `front_matter.py`; `workflow/`, `card_distillation/`, `card_review/`, `card_states/`, `data_review/`; its docstring lists each part) |
| Research | `memorive/research/workspace`, `memorive/research` (`runtime.py` and the files next to it, `briefing/`), `memorive/research/discovery`, `memorive/research/recommendations`, `memorive/research/reports`, `memorive/research/analysis`, `memorive/research/opportunities`, `memorive/research/retrieval`, `memorive/research/ranking`, `memorive/research/knowledge_feedback` (knowledge drafts) |
| Sessions | `memorive/sessions` (`controller.py`, `archive/`, `companion/`, `refinement/`; its docstring lists each part) |
| Models | `memorive/models` (`validation/` sends every request; `execution/`, `calls/` with the call ledger, `cli/` with the command-line tools, endpoints, scheduling, identity, pricing, reply size; `gateway/` model transport with the prompt files, `local/` local model servers; its docstring lists each file) |
| Exams | `memorive/exams` (one module or package per exam family, `runner/` WorkflowExams, `evaluation/` scoring and pack code, `resources.py` where the packs are; its docstring lists each file), `memorive/exams/data_anomaly.py` |
| Shared basics | `memorive/platform` (file and folder names, canonical JSON and whole-file writes, the secret check, the bundled root certificates, profile folders, the runtime log, the writing language, progress events of long steps; its docstring lists each file; `jobs/`, `ledger/` the run ledgers and writer lock, `decisions/` design decision records, `errors.py`, `credentials.py`) |

During v2.00 the packages move into `source/memorive/<area>/` (desktop, documents, research,
sessions, models, exams, platform); each row names what is already there first.
The exams are in `memorive/exams`; `memorive/desktop/settings` keeps re-exporting the exam executors
for older imports.

### Who keeps which data

From v2.00 the research data, imported conversations, storage locations and review notes are plain files,
with the databases as an index that can be rebuilt. [DATA_FILES.md](DATA_FILES.md) gives the folder layout, the
file formats, the order of a write and what a rebuild covers; its table "What is kept in files" says which data
is in files. Every kind kept in files writes through `memorive/platform/records`; a new kind follows that page
and registers in `memorive/research/workspace/file_kinds.py` (or keeps its files beside its own store, as the
session archive does).

| Data | Kept by |
| --- | --- |
| Settings, model profiles, CLI templates, credentials (by reference) | `memorive/desktop/settings` (`store.py`, `credentials.py`) |
| Model snapshots, call attempts and results | `memorive/models/execution` (`research_chat_profiles/` and the like), the call ledger in `memorive/models/calls/ledger.py` |
| Imported files and processing jobs | `memorive/documents/inbox`, `memorive/documents/workflow`, `memorive/platform/jobs` (job stores) |
| A paper's product files: RawMD, CleanMD, chunks, cards, analyses | `memorive/documents/processing`, `memorive/documents/card_distillation`, `memorive/documents/card_states` (review state in the card); read through `memorive/documents/library` |
| A paper's bibliography and short name ("Kim2021 Sleep and memory"), the user's own short name | `memorive/documents/library/bibliography.py` (`library/bibliography.jsonl`); the names are made by `memorive/platform/naming.py` |
| Research projects, conversations, answers, knowledge, memory, project working memory | `memorive/research/workspace`: files under `projects/` and `global/` (`file_kinds.py` lists the kinds), the SQLite store as their index |
| The vectors step 02 makes of a paper's chunks: in Chroma for step 06 of the same paper, and once more for the research search | `document_embed_embed.py` and `chunk_vectors.py` in `memorive/documents/processing` (`chunk_vectors.sqlite3` next to Chroma's folder) |
| The vectors of a research project's excerpts, taken over from those of step 02 or made with a vector model the user chose; they can be made again | `memorive/research/ranking/piece_vectors.py` (`research_vectors.sqlite3` next to the research store) |
| Imported chat sessions and refinement tasks | `memorive/sessions/archive` (files under `library/sessions/`, its SQLite file as their index), `memorive/desktop/current_task/refinement_tasks.py` |
| `README.md` and `AGENTS.md` of the data root, written at each start (README.md in the interface language, AGENTS.md in English) | `memorive/platform/records/guides.py` |
| Exam plans, results and score history | `memorive/exams` (`score_history.py`, the `workflow_exams/` run folders) |
| Messages, window state, work log | `memorive/desktop/messages`, `memorive/desktop/service/control_store.py`, `memorive/desktop/work_log` |
| Where the running program, a portable copy's data and the desktop's own folder are | `product/desktop/active_place.py`; Setup and the update helper: `Engine.DesktopFolder`, `StateFolder`, `WebViewPath` in `installer/windows/installation_cross_setup.cs` |
| Where the data of an installation is; where it was before, and a move that is under way | `current.json` and the other records in the program folder (`product/desktop/data_move/switch.py` lists them); `data-moves.json` there (`record.py`) |
| Folder layout of a profile; where the files of a document job lie and how its products are named | `memorive/platform/folders` (`places.py`) |
| Storage locations: the folders on other drives that hold products of papers, and which job's products are in which | the register `core_jobs/storage.sqlite3` and the file that keeps it, `library/locations.json` (`memorive/platform/folders/storage.py`); written by the desktop service only (`memorive/documents/storage`) |
| Runtime log | `memorive/platform/logs` |

## Running the tests

The tests are in the Git repository only: source archives (the ZIP that GitHub offers and the
release source packages) leave `memorive_desktop/tests` out, so clone the repository to run them.

Use a Python 3.13 environment with the packages from `requirements-build.lock` plus
`pytest` (`pytest-timeout` is optional). Keep it apart from the build environment of BUILDING.md,
which refuses extra packages. Run from the repository root:

```powershell
python .\memorive_desktop\tests\run_tests.py
python .\memorive_desktop\tests\run_tests.py .\memorive_desktop\tests\test_research_qa_flow.py
```

`run_tests.py` points every data folder (app data, logs, the vault, temporary files) at a new
throw-away folder and then runs pytest. Do not run plain `pytest`: the product code would write into
your real Memorive data, so `tests/conftest.py` stops any run in which these folders are not set or
lie inside a real data folder. Outside pytest, a script that imports a test module through the tests
package (`import tests.<module>`) is stopped unless `MEMORIVE_OPS_ROOT` is set (`tests/__init__.py`).
A script run inside the tests folder, or with that folder on its path, imports the module by its own
name and is not stopped: a script that runs test helpers points every data folder at a throw-away
folder first.

The background service binds every data folder to its profile when it starts. A component you call
on its own, or an example you run, uses `%LOCALAPPDATA%\Memorive\runtime` instead: the log, the
model cache, review reports and ledgers go to its `ops` folder, documents to `sandbox` and the vector
store to `vector-store` (`source/memorive/platform/data_folders.py`). Each `MEMORIVE_*` variable that
`run_tests.py` sets moves one of these folders.

After changing files under `source/`, `product/` or `ui/`, update the manifests as BUILDING.md
describes (`build_pages.py` for `ui/`, then `sync_manifests.py`); the build refuses files whose
hash differs from the manifest.

## Trying research Q&A

```powershell
python .\memorive_desktop\examples\research_qa.py
```

The example makes a research workspace in a new temporary folder, adds a synthetic paper, asks one
question with a stand-in model and prints the job status, the answer, its citations, the search words
and the excerpts the model was shown. No real data folder and no network is used. Read
`examples/research_qa.py` from the top: it follows the steps below in order.
`tests/test_research_qa_example.py` runs it, and `tests/test_research_qa_flow.py` uses the same paper
to cover every way a question can end. `tests/test_research_qa_search.py` covers what a question is
answered from.

## Trying document processing

```powershell
python .\memorive_desktop\examples\document_processing.py
```

The example writes a one-page synthetic paper as a PDF, runs the local document processing on it
(RawMD, CleanMD, Chunks; no model) and distills an evidence card with a stand-in model gateway, then
prints the files of the paper's folder and each card field with the chunks it cites. Everything goes
into a new temporary folder; no real data folder and no network is used.
`tests/test_document_processing_example.py` runs it.

## A research question, from the window to the saved answer

| Step | Where |
| --- | --- |
| The chat page sends `memo.ask` and then polls `memo.job_status`. | `ui/integrated/routes/chat/answers.js` |
| `ProductApi.call` hands the research workspace's methods (`DESKTOP_METHODS` in `service.py`) to the workspace. On first use it creates the workspace with `create(...)`, passing the settings service, library, local models, profile folders, its own `call` and `stage_inbox_paths`; `create` also gives the workspace the model function. | `source/memorive/desktop/api/product_api.py`, `source/memorive/research/workspace/desktop.py` |
| `ResearchWorkspace.call` dispatches the method; `ask()` passes the question on. | `memorive/research/workspace/service.py` |
| `AnswerVersions.enqueue` checks the request, freezes the model choice, answer style, memories and research topic in a `QUEUED` job, and hands the job to the worker pool. Answering again (`memo.answer_retry`) goes through `AnswerVersions.retry` to the same place. | `memorive/research/workspace/answer_versions.py` |
| The worker runs `answer_job()`: `AnswerJob.start`, `gather_evidence`, `build_request`, `ask_model`, `check_answer`, `save_answer`; any error goes to `record_failure`. The module docstring lists what each step does. | `memorive/research/workspace/answering.py` |
| `gather_evidence`: a chat model writes search words; `search` finds excerpts by words and by vectors, those step 02 made unless the user chose otherwise; of at most 32 documents (or of those a conversation names itself) the pages are candidates too; `compose` fits them into the request. | `memorive/research/workspace/search_words.py`, `memorive/research/ranking/research_ranking.py`, `word_search.py`, `piece_vectors.py`, `processed_vectors.py`, `memorive/research/workspace/context_selection.py` |
| The model function freezes the chosen model profile (`settings.research_chat_freeze`) and runs it (`settings.research_chat_execute`). | `memorive/research/workspace/desktop.py` |
| The settings service runs the call: the snapshot is sent once, temporary failures and replies that cannot be used are tried again, the call is counted. | `memorive/desktop/settings/controller.py`, `memorive/models/execution/` |
| The request itself is sent by the model validation runner. | `memorive/models/validation/runner.py` (`execute_structured_chat`) |

**Cancel.** `memo.cancel` (`ResearchWorkspace.cancel`) marks the job `CANCELLED` at once. The steps of
`AnswerJob` check for this between them. A model call already running is not stopped: when it
returns, `save_answer` discards the answer and keeps the call's usage on the job as `late_usage`.

**Restart.** When the app starts, the workspace is opened with `recover=True`, and jobs that were
`QUEUED` or `RUNNING` become `INTERRUPTED` ("Restarted; retry explicitly"); see
`ResearchWorkspace.__init__`. A job keeps the model snapshot its question was sent with
(`note_model_snapshot`, called by the model function in `desktop.py`). Once the desktop has wired
the workspace, `finish_answers_received_before_restart` asks the settings service for the result
it kept under that snapshot (`settings.research_chat_result`). If there is one, the job is answered
again through the normal steps with that result in place of the model call: the answer
is saved from the evidence kept with the call (`sent_request`), nothing is sent. Without a kept result the job stays `INTERRUPTED`, and the user
can ask again from the window.

## Where to change what

| To change | Open | Run |
| --- | --- | --- |
| How a page is laid out and coloured: type, sizes, corners, frames, the colour of each role, text beside controls, settings rows, the side panel, results | `ui/LAYOUT.md` and `ui/COLOURS.md` (the rules), the style sheets they name | `build_pages.py`, `test_page_*.py` |
| When a failed model call is tried again, which reply to a research question cannot be used and is asked for again, how often, how long to wait | `memorive/models/execution/retry.py` | `test_model_execution.py` |
| How a model profile is frozen and a call is sent once | `memorive/models/execution/runs.py` | `test_model_execution.py` |
| Which model profiles research may choose | `profile_options` in `memorive/research/reports/models.py`; the desktop supplies its data in `catalog()`, the window-less process in `memorive/research/workspace/headless_models.py` | `test_research_model_catalog.py` |
| The instructions the model is given | `CHAT_RULES` in `memorive/models/gateway/research_prompt_cache.py`; for an agent job `instructions()` in `memorive/research/opportunities/research_opportunities.py`; `AnswerJob.build_request` chooses between them | `test_research_qa_flow.py` |
| The answer styles the user picks, and what an Agent is told of the one picked (`memo.capabilities`, a hand-off) | `memorive/models/answer_styles.py` (`for_agent`); the program an Agent starts reads the saved style in `memorive/research/workspace/headless_models.py` | `test_answer_style_for_agents.py` |
| The answer format the model must return | `ANSWER_SCHEMA` in `memorive/research/workspace/desktop.py`; `AnswerJob.build_request` ties it to the excerpt ids | `test_research_qa_flow.py` |
| The search words a chat model writes for a question, and which model writes them | `memorive/research/workspace/search_words.py`; `AnswerJob.search_words` | `test_research_qa_search.py` |
| How excerpts are found and ordered: words, rare words, vectors, the user's weights, how much of one document | `search` in `memorive/research/ranking/research_ranking.py`; how text is cut into words and pieces in `word_search.py`; the weights in `research_policy.py` | `test_research_search.py`, `test_word_search.py` |
| When vectors are made or taken over, what identifies them, where they are kept | `memorive/research/ranking/piece_vectors.py`; wired in `ResearchWorkspace.__init__` | `test_piece_vectors.py`, `test_processed_vectors.py`, `test_research_search.py` |
| How a research piece gets its vector from step 02's chunks; what step 02 keeps for it | `memorive/research/ranking/processed_vectors.py`; `memorive/documents/processing/chunk_vectors.py` | `test_processed_vectors.py`, `test_chunk_vectors.py` |
| The settings page of research chat and connections as one document (its developer mode), its presets | `memorive/research/workspace/research_settings.py`; the presets of access: `ACCESS_PRESETS` in `developer_api.py` | `test_research_settings.py` |
| The working memory agents keep of a project (beta): what is kept, how it is found, what agents are told of it | `memorive/research/workspace/work_memory.py`; the permission: `SCOPES` in `developer_api.py`, its box in `developer-clients.js` | `test_work_memory.py` |
| When a question is sent to step 02's vector model | `PieceVectors.scores` in `piece_vectors.py`; who may send it to a service: `may_send` in `AnswerJob.gather_evidence` and `developer_api.py` | `test_processed_vectors.py` |
| How many characters a request may hold, for which model | `CONTEXT_CHARS` in `store.py`; `request_chars` in `context_selection.py` | `test_research_qa_search.py` |
| Which excerpts go into the prompt, and how much of each | `AnswerJob.gather_evidence` and `AnswerJob.model_context` in `answering.py`; `compose` in `context_selection.py` | `test_research_qa_search.py`, `test_context_selection.py` |
| How an answer is checked (text present, only shown excerpts cited) | `answer_fault` in `memorive/models/execution/retry.py`, for the tries and for `AnswerJob.check_answer` | `test_model_execution.py`, `test_research_qa_search.py` |
| A question no excerpt was found for: what the answer says is missing, the [AI] background, no value from memory | `memorive/research/workspace/no_material.py`; `AnswerJob.build_request` and `ask_model` switch to it | `test_research_qa_no_material.py` |
| What a new conversation searches (the whole project; the user can narrow it) | `ResearchWorkspace.thread_create` in `service.py`; `scope_ids` in `attachments.py` | `test_research_qa_no_material.py`, `test_attachments.py` |
| The message a research run leaves when it finishes or fails | `post_result_message` and `_failure_message` in `memorive/research/runtime.py`; they hand the event to `MessagesProductController.post_event` | `test_research_discovery_feedback.py` |
| Where a message about a research run leads; research runs on the current-task page | `memorive/research/routes.py` | `test_research_discovery_feedback.py` |
| What is saved with an answer, answer versions | `AnswerJob.save_answer`, `answer_versions.py` | `test_research_qa_flow.py`, `test_workspace_answer_context.py` |
| How a PDF becomes Markdown: the order of the lines, headings, paragraphs, tables, exponents | `memorive/documents/processing/engines/pdfium/` (its docstring lists the steps); `pdfium_engine.py` next to it says which pages go to the page OCR and which papers to Memorive-PDF | `modules/document_processing/test_pdfium_layout.py`, `test_pdfium_engine.py` |
| Papers in some old fonts and files PDFium cannot open: Memorive-PDF, a program of its own with PyMuPDF | `memorive_pdf/` beside this folder; how it is found, started and read: `memorive/documents/processing/engines/pdf_component.py` | `modules/document_processing/test_pdf_component.py`; its own in `memorive_pdf/tests` |
| What a glyph without a text map becomes; a table of an old font | `memorive/platform/pdf/glyphs.py`, `old_font_tables.py` | `modules/document_processing/test_pdfium_glyphs.py` |
| How a document becomes numbered, searchable excerpts | `excerpts_of` and `EvidenceIndex` in `memorive/research/workspace/evidence.py` | `test_evidence_index.py`, `test_research_qa_flow.py` |
| When an excerpt counts as stale, and how often its files are hashed | `EvidenceIndex.read` and `checking_each_file_once` in `evidence.py`; the blocks are opened in `AnswerJob.run` and `AnswerVersions.validate_context` | `test_evidence_index.py`, `test_research_qa_flow.py` |
| Which material a conversation draws on; files added in the window | `scope_ids`, `configure`, `attach` in `memorive/research/workspace/attachments.py` | `test_attachments.py`, `test_workspace_vision_and_handoffs.py` |
| Agent settings; the folder prepared for a desktop agent app, with the memo-research Skill copied in | `memorive/research/workspace/agents.py`; its texts in `memorive/platform/language/handoff.py` | `test_research_workspace_inputs.py`, `test_workspace_vision_and_handoffs.py`, `test_memo_research_skill.py` |
| The command with which agents, plugins and the Skill's scripts start Memorive | `program_command` in `memorive/platform/program_entry.py`; the entry it names: `StableLaunch` in `installer/windows/update_entry.cs`; which research workspace an agent opens: `workspace_arguments` there and `product/desktop/integrated_agent.py` | `test_program_entry.py`, `test_agent_workspace.py` |
| Which processes hold the update lock of the user's data, and which version may open it | `product/desktop/update_startup.py`; those that need it alone: `update_transaction.cs` in `installer/windows`, a move of the data | `test_update_startup.py` |
| Moving the data folder to another place: what may take it, the copy, the records, the old folder | `product/desktop/data_move/` (its docstring lists the parts); the settings' calls: `product/desktop/data_location.py`; ending what uses the data while the window stays: `_stop_for_data_move` in `memorive/desktop/api/window.py` | `test_data_move.py`, `test_data_move_run.py` |
| A portable copy that was moved after an update: its records name the new place again | `follow_moved_copy` in `product/desktop/data_move/switch.py`; `StableLaunch.Records` in `installer/windows/update_entry.cs` starts it | `test_data_move.py` |
| The folders Setup proposes | `Engine.DefaultProgram`, `DefaultData` in `installation_cross_setup.cs`; `InstallPathPolicy` in `html_host.cs` (both in `installer/windows`) | No test |
| Which processed papers can be added to a research project | `memorive/research/workspace/library_bridge.py` | `test_library_for_research.py` |
| Connected apps: bringing papers in, what is followed afterwards, outputs, where an excerpt opens | `memorive/research/workspace/connections.py` | `test_connections.py`, `test_connected_sources.py`, `test_connected_changes.py`, `test_connected_questions.py` |
| What a companion may call and what it is given; several calls by one process | `memorive/research/workspace/companion.py` | `test_companion.py` |
| The notes Memorive keeps in Obsidian and Zotero, and what is the reader's own in them | `memorive/research/workspace/connected_notes.py` | `test_connected_notes.py` |
| The companions in Obsidian and Zotero: the panel and the texts they share, each app's own side | `integrations/shared/`, `integrations/obsidian/memorive-companion/plugin.source.js`, `integrations/zotero/memorive-companion/main.js`; after a change of the first two run `tools/package_companions.py --build` | `test_companion_plugins.py` (stand-ins of both apps in `companion_hosts.js`) |
| Getting a companion in place: the apps' folders on this computer, the companion in a vault, what it sent to be looked through | `memorive/research/workspace/companion_setup.py`, `memorive/desktop/api/research_memo.py`, `ui/integrated/routes/settings/research-connections.js` | `test_companion_setup.py` |
| What a connected device is shown when its document is processed | `job_results` in `memorive/research/workspace/desktop_connections.py` | `test_library_for_research.py` |
| A question asked of a delivered card: the request, what its task is frozen with, its steps (06 to 09 on the card task's files), the version it records | `memorive/documents/workflow/card_analysis.py`; the steps in `executor.py` (`_run_card_analysis`), the copies of the card and chunks in `worker.py`; its readiness in `_plan_blockers` of `memorive/desktop/current_task/workflow_mapping.py`; the window's call `inbox.request_card_analysis` | No test in the repository yet |
| What a person opens before a paper's run is confirmed (by its plan); the review of each analysis asked of its card | `memorive/documents/library/paper_review.py`; `REVIEW_ARTIFACTS` in `memorive/documents/workflow/contracts.py` | `test_cli_requests_and_paper_review.py` |
| Which task a paper's library row shows; the analyses asked of its cards on that row | `_sync_core_artifacts` and `_asked_analyses` in `memorive/documents/library/product_controller.py`; the rows of an analysis task in `core_products.py` | `test_library_listing.py` |
| An agent asking a question of a card (`memo.job_submit` kind `analysis_for_card`), and what `memo.job_status` gives of it | `developer_api.py`; `queue` and `_asked_of_card` in `connections.py`; `analysis_submit` and `analysis_status` in `desktop_connections.py` | No test in the repository yet |
| Knowledge drafts from answers: proposing, reviewing, retracting, revisions, the note written on acceptance | `memorive/research/knowledge_feedback/research_ingest.py` | `test_knowledge_drafts.py` |
| Session refinement: what the model must answer, the typed items made from it | `memorive/sessions/refinement/model_channel.py`, `memorive/sessions/refinement/refinement.py` | `test_refinement_model_output.py` |
| What a card review checks of a comparison's numbers without a model: the number of another table's condition, a stated difference that does not come out | `memorive/documents/card_review/comparison_checks.py`, `table_conditions.py`; how a text names a table, a row and a column: `memorive/documents/processing/table_words.py`, shared with `sentence_check.py` | `modules/evidence_review/test_repair_flow.py`, `test_sentence_check.py` |
| Card review states (pending, active, quarantined), automatic review, the admission log | `memorive/documents/card_states/machine.py`, `card_io.py`, `dispatch.py`, `knowledge_admission_log.py` | `test_card_review_states.py` |
| Custom command-line model tools: the template, how it is run, how its output is read | `memorive/models/cli/templates.py`, `template_execution.py` | `characterize/test_cli_templates.py` |
| How a model request is sent: API, command-line agents, embeddings, OCR | `memorive/models/validation/runner.py`: a structured chat goes `execute_structured_chat` (checks, limits, prompt) → `_send_api`, `_send_cli` or `_send_local` → `_chat_result`, with one request's state on `_ChatAttempt`; the API and command-line routes in `api_route.py` and `cli_route.py` next to it; model-name patterns and API endpoints in `memorive/models/endpoints.py`; the workflow exam's own part in `memorive/exams/runner.py` | `test_analysis_provider_transport.py`, `test_model_execution.py` |
| What the app reads from a PDF: page counts, text, positions, page pictures, metadata | `memorive/platform/pdf/reader.py`; everything that only reads a PDF calls `open_pdf`. Converting one to Markdown: the engines in `memorive/documents/processing/engines/` | `test_pdf_reading.py` |
| The front matter at the top of RawMD, CleanMD and card files | `memorive/documents/front_matter.py`; every reader of those files uses it | `test_front_matter.py` |
| Which files research may read: below the root, not through links, not in private folders; bundles added as attachments | `safe_path` in `memorive/research/workspace/material_files.py`; `load_bundle` in `skill_bridge.py` | `characterize/test_path_checks.py` |
| What happens to a question that was running when the app restarted | `_recover_after_restart` and `finish_answers_received_before_restart` in `memorive/research/workspace/service.py`; `stored_result` in `memorive/models/execution/runs.py` | `test_research_qa_flow.py`, `test_model_execution.py` |
| The name an exam's scores are saved under, and when a saved score is reused | `EXECUTOR_REF` of each exam executor; `ExamScoreHistory` in `memorive/exams/score_history.py`; `build_cache_binding` in `memorive/exams/outcomes.py` | `test_scores.py` |
| What a window page shows and how it is laid out; adding a route, a setting, a dialog or a text | `ui/integrated/` (one folder per route under `routes/`, shared parts under `shared/`); `ui/README.md` says how | `tools/build_pages.py`, the page check before and after the change (`tools/page_check/README.md`), then the tests that read the page sources through `tests/page_sources.py` and `test_library_inbox_navigation.py`, `test_lifecycle_surfaces.py`, `test_window_close_and_caption.py` |
| A method the window calls with `window.pywebview.api.call` | its method set in `memorive/desktop/api/common.py` and the controller of its area; the page side is the route's `bridge.js` | the area's tests, `test_lifecycle_surfaces.py` |
| A name, method or event of the page that the Python code uses | "From Python to the page" in `ui/README.md` lists them with their Python callers | the whole suite |
| Colours, type sizes, the window frame shared by all routes | `ui/integrated/shared/tokens.css`, `typography.css`, `shared/frame/`, `shared/window-frame.js` | `tools/build_pages.py`, then look at the window in all three languages |

Run the whole suite before you finish; the files above are the quick check while you work.

## Code the window does not start

Some packages are not reached from the window's own code. They run when an operator calls
them, when a run loads them by name, or when a caller passes them the data they need. They are
kept and shipped; this list says how each one is entered.

| Code | How it is entered | Notes |
| --- | --- | --- |
| Exam modules, `memorive/exams/evaluation/` | The desktop service builds the exam executors when it starts (`service_main.py`); the settings page no longer starts exams and reads earlier results through `settings.workflow_exam_status`. `exam_package()` in `memorive/exams/resources.py` names this package and the folder of the exam packs (`memorive_model_evaluation/assets`, not in the public repository), and the executors in `memorive/exams` import its submodules with `importlib.import_module`. | A search for import statements does not find them. |
| Inherited exam scores: `_validate_workflow_exam_catalog` in `memorive/exams/runner/workflow_exams.py` and `_validate_workflow_exam_catalog_v8` in `memorive/exams/runner/catalog_validation.py` | `WorkflowExams(catalog=...)` in `runner/workflow_exams.py`. The desktop passes `None` (`service_main.py`: new installations have no inherited results), so the reader runs only when a caller supplies a catalog. | Reads score catalogs saved by earlier versions; kept so those stay readable. |
| Command-line agent adapters in `memorive/models/gateway/execution_core/adapters/`: `claude_code.py`, `codebuddy_code.py`, `gemini_cli.py`, `github_copilot_cli.py`, `kimi_code.py`, `qwen_code.py` | Component API: build the adapter with its policy and call it. | The window runs command-line models through the model runner instead: `memorive/models/validation/cli_route.py` builds the command (`_cli_argv`) and `runner.py` runs it. Of the adapters in that folder only `codex_cli.py` is used on that path: its parser reads the event stream a Codex run prints. |
| Field-vector index tools in `memorive/research/ranking/` (`cli.py`, `candidate_index.py`, `migration.py`, `locator.py`, `field_vectors.py`) | `python -m memorive.research.ranking --input <request> --output <receipt> --root <run folder> --cutoff <UTC time>` (from `memorive_desktop/source`), where the request's `operation` is build, migrate or validate. | Research Q&A uses `research_policy.py`, `research_ranking.py`, `research_rule.py`, and through `research_fields.py` and `query_dimensions.py` the input checks in `shadow_contracts.py`. |
| Shadow ranking modules in `memorive/research/ranking/`: `aggregation.py`, `providers.py`, `candidate_union.py`, `counterevidence.py`, `field_search.py`, `semantic_field_profiles.py`, `semantic_field_search.py`, `semantic_shadow_contracts.py`, `source_snapshot.py`, `structural_candidate.py`, `retrieval_calibration_block_role_calibration.py` | Direct import only: neither the app nor the command line above reaches them. The tests import them. | |
| Knowledge feedback contracts: `memorive/research/knowledge_feedback/contracts.py`, `eligibility.py`, `lineage.py`, `penalty.py`, with `memorive/documents/card_states/knowledge_submission.py`, `derived_knowledge_artifact.py` and `memorive/documents/registry/knowledge_feedback_adapter.py` | `memorive/documents/card_states` and the artifact registry import `contracts.py` and `eligibility.py`; `lineage.py` and `penalty.py` have no caller outside the package; the submission and preview modules are called by the artifact registry or only by tests. None of them writes a card, the registry or an index. | Saving an answer as knowledge in the window goes through `memorive/research/knowledge_feedback/research_ingest.py`, not through these. |
| Research opportunity pipeline: `memorive/research/opportunities/core.py`, `memorive/documents/card_states/opportunity_submission.py`, `memorive/documents/card_review/opportunity_verification.py` | Component API. | Research Q&A uses `memorive/research/opportunities/research_opportunities.py` and the eight comparison concepts `CONCEPT_ORDER`, which producer and verifier share from `memorive/research/opportunities/canonical.py`. The opportunities the window finds come from `facts.py`, `finder.py` and `runs.py` in the same package, not from this pipeline. |
| Document conversion command line | `python -m memorive.documents.processing.document_conversion.cli` with probe, verify-structure or convert | The way to `DocumentConversionFacade`, with `test_document_conversion.py`. The app converts with `document_convert_convert.py` and the engines in `memorive/documents/processing/engines/` instead. |
| Local model components: the packages `memorive/models/gateway/local_capability/`, `local_embedding/` and `model_api_relay/` | Component API: the broker's `execute()` in `local_capability/broker.py`, `LocalEmbeddingSeam.execute()` in `local_embedding/seam.py`, `SafeRelayClient.invoke()` in `model_api_relay/client.py`. Each needs its configuration from the caller and is off by default. | `python -m memorive.models.gateway.local_capability` prints status and diagnostics only. |
| Evidence review orchestration, `memorive/documents/card_review/review_orchestration/` | Its operator (`operator.py`): `create_or_get_job`, `pause`, `resume`, `cancel`, and `dispatch_once` with an execute function the caller supplies. | |

## Marks in the code

Two kinds of code look like mistakes or leftovers and are neither. Each place says so in a comment or
at the top of its module, in words a search finds:

| Mark | What it says |
| --- | --- |
| `COMPATIBILITY (兼容):` | Works with something outside this version: another program, data written by an earlier version, or code that imports an earlier name. A search of the repository finds no caller, or nothing that still writes the data. That is no reason to remove it. |
| `EASTER EGG (彩蛋), intentional:` | Odd on purpose, such as the garbled face after five clicks (`product/desktop/desk_assistant/player.py` and `face_texts.py`, `ui/integrated/shared/decorations.js`). Not an encoding bug. |

After the mark comes what it serves, how it is entered, and the test that keeps it, if there is one.
New code that reads an old path, file or field gets the mark when it is written. Some names say
`legacy` and are in use (`CapacityRoute.LEGACY_SINGLE_PASS`, `legacy_distill`,
`EvidenceIndex.legacy_lexical_search`, the download folders `legacy_roots`); a comment there says so.
The Skill's C sources say "Compatibility code" instead.

## Compatibility code

Search for `COMPATIBILITY (兼容)`; the tables name the main places. "No test" means that a change can
break it unseen: try it by hand.

### For programs outside this repository

| Code | What it is for | Who calls it | Test that keeps it |
| --- | --- | --- | --- |
| `memorive/research/workspace/skill_install.py` | Installs the memo-research Skill into the skills folders of Claude Code, Codex, Grok Build (formerly Cursor), Antigravity, GitHub Copilot, OpenCode, DeepSeek Harness and CodeBuddy. `AGENTS` says where each agent keeps Skills and when that was checked; `PROJECT_FOLDERS` is where a hand-off folder (`agents.py`) puts its copies. | An Agent's switch on Settings › Agent Access (`agent_connect.py`); the agents read the installed copy. | `tests/test_skill_install.py`, `tests/test_memo_research_skill.py` |
| `memorive/research/workspace/agent_forms.py` | Tells the command of an external access in the form each agent reads: Codex, Claude Code, DeepSeek Harness, Antigravity. It says when each form was checked, and against what. | `DeveloperAPI.config` (`memo.developer_config`): the settings page shows and copies it. | `tests/test_research_settings.py` |
| `memorive/research/workspace/agent_connect.py` | The table of Agents on this computer with a switch each: finds the Agents of `skill_install.AGENTS` (a program on PATH or a home folder), turns their access on and off together with Memorive's MCP entry and the memo-research Skill. The entry goes in by the Agent's own `mcp add` / `mcp remove` (Codex, Claude Code, Antigravity, GitHub Copilot, CodeBuddy: `RUNS`, `ADD`, `REMOVE`), else into its config file (Grok Build, OpenCode, and the others when their program is not on PATH: `CONFIGS`), which is copied to the backups first and of which only Memorive's entry is written or taken out; DeepSeek Harness gets the entry to copy. Each table says when it was checked and where. | The settings page's normal mode (`memo.agent_detect`, `memo.agent_connect`, `memo.agent_disconnect`, `memo.agent_add`); the research page's hand-off (`memo.agent_connected`); an Agent the user tells to connect itself (`agent_entry.py --agent-connect` / `--agent-disconnect` / `--agent-detect`, which `Memorive.exe --memo-agent` runs; `integrations/developer/MEMORIVE_AGENT.md`). | `tests/test_agent_connect.py` (stand-in programs on a test PATH) |
| `memorive/research/workspace/skill_runner.py` and the `--memo-bridge` / `--memo-sources` options of `product/desktop/app.py` | Runs the Skill's `scripts/memo_bridge.py` or `scripts/sources.py` with Memorive's own Python, on a computer without Python; `sources.py` then reads PDFs with Memorive's own reading (`skill_pdf.py`). | Agents following `SKILL.md` and a hand-off's `START_HERE.md` (the "bridge" command of `transport.json`). | `tests/test_skill_runners.py` |
| `integrations/skills/memo-research/c/`, built into `bin/memo_bridge.exe` by `tools/build_skill_bridge.py` (called by `tools/build_memorive.py`) | The C version of `memo_bridge.py`: the same commands, output and files, as a console program. | Agents following `SKILL.md` (`<skill>/bin/memo_bridge.exe`). | `tests/test_skill_runners.py` (builds it with Visual Studio's C compiler) |
| `memorive/models/gateway/execution_core/adapters/`: `claude_code.py`, `codebuddy_code.py`, `gemini_cli.py`, `github_copilot_cli.py`, `kimi_code.py`, `qwen_code.py` | Driving these command-line agents as models through the execution core. | Component API; see "Code the window does not start". | `tests/modules/model_gateway/test_<name>_adapter.py` |
| `memorive/models/gateway/model_api_relay/` | API endpoints and relays other than the providers' own. | Component API. | `test_model_api_relay.py` |
| `memorive/models/gateway/local_embedding/`, `local_reranker/`, `local_multimodal_ranker/` | Embedding, reranking and ordering with a model on this computer. | Component API; the calibration command line; the rank mode `multimodal_listwise`. | `test_local_seam.py`, `test_local_reranker_*.py`, `test_local_multimodal_ranker.py` |
| `memorive/models/gateway/vision_qualification/` | The image interfaces of Claude, OpenAI and command-line models. | Component API. | `test_vision_qualification.py` |
| `memorive/models/gateway/reviewer_batch.py` | Anthropic's batch interface. | Component API. | `test_reviewer_execution_safety.py` |
| `memorive/models/provider_aliases.py` | The other names under which a provider's official API accepts a model. | Model identity checks, prices, exams. | `test_cache_metrics.py` |
| `memorive/documents/processing/document_conversion/office_legacy_bridge.py` | .doc, .ppt and .xls files, with the installed Office. | The document conversion command line; the inbox takes no such file. | No test (it needs Office) |
| `memorive/platform/pdf/old_font_tables.py`, `old_type1_tables.py` (data) | PDFs made with old fonts whose text layer is wrong. | `glyphs.py` there, and Memorive-PDF, which takes both files | `tests/modules/document_processing/test_pdfium_glyphs.py`, `tests/test_legacy_cfont_names.py` |
| `memorive_pdf/source/memorive_pdf/legacy_*.py` | The same PDFs, through PyMuPDF; needed for fonts that depend on the PDF's own encoding. | `conversion.py` there | `memorive_pdf/tests` |
| The engine name `pymupdf4llm` in `memorive/documents/processing/engines/pdf_component.py` | `convert(engine="pymupdf4llm")` from when PyMuPDF was part of the app. | Component API. | `test_pdf_component.py` |
| `memorive/sessions/controller/local_cli.py`, the Codex usage fields in `adapters/codex_cli.py` | Session files and event streams of older Codex versions. | The sessions page; Codex requests. | `test_codex_cli_adapter.py` |

When `memo_bridge.py` or `drafts.py` changes, change the C version too: the test compares what both
print and write on the same hand-off.

### For data written by earlier versions

| Data | Read by | Test that keeps it |
| --- | --- | --- |
| Settings v1 to v5; preferences, literature sources and external sources of earlier shapes; saved verifications | `memorive/desktop/settings/`: `store.py` (`_OLD_FILES`), `controller.py`, `literature_sources.py`, `external_sources.py`, `leaderboard.py`, `verification_state.py`; `memorive/models/cli/templates.py` | `test_workflow_embedding_split.py`, `test_real_local_product_successor.py`, `test_source_keys_and_refinement_files.py` |
| Messages, control state and desk assistant files (some fields are kept so that an earlier version can still read them) | `memorive/desktop/messages/`, `memorive/desktop/service/control_store.py`, `memorive/desktop/assistant/` | No test for the assistant's v1 and v2 preferences |
| Jobs from before embedding was a step of its own | `memorive/desktop/current_task/contracts.py`, `product_controller.py` | No test |
| Job pickles that name classes by their earlier places | `memorive/platform/pickle_compat.py` | `characterize/test_old_job_pickles.py` |
| Jobs with one folder per step | `memorive/platform/folders/migration.py` | `test_dashboard.py` in part |
| Markers of finished embedding that were recovered from chunk ids alone | `memorive/documents/processing/chroma_durability.py` | `test_vectors_of_changed_text.py` |
| Cards of shape v6 and older, whose list items share their field's anchors and whose comparisons have none | `item_anchor_positions` in `memorive/documents/card_distillation/card.py`, which entries, card review and repair all read through | `test_card_entries.py`, `test_card_entry_versions.py`, `modules/evidence_extraction/test_list_item_anchors.py` |
| Cards of shape v1 to v5, fact ids of earlier cards, cards without an owner | `memorive/documents/card_distillation/config.py` (the shapes), `fact_identity_evidence_extraction_fact_identity.py`, `memorive/research/retrieval/ownership.py`, `document_context.py`, `candidate_retrieval.py` | The card and retrieval tests; none for the fact ids |
| Registry version 1, run ledger rows of version 1, lock files with a process id | `memorive/documents/registry/`, `memorive/platform/ledger/` | `test_registry_v1_read_compat.py` |
| Data reviews without a language, refinement drafts v3 and the single draft file of before v2.00 | `memorive/documents/data_review/store.py`, `memorive/documents/library/refinement_markdown.py`, `memorive/sessions/controller/refinement_tasks.py` | `test_refinement_versions.py`, `test_refinement_restart.py` |
| Files of earlier browser extensions and of the site sync; the sessions page state | `memorive/sessions/controller/browser.py`, `state.py`, `memorive/sessions/companion/site_profiles.py`, `memorive/sessions/archive/` | `test_browser_companion_setup.py`, `test_archive_and_settings_regressions.py` |
| Research conversations of before answer branches and answer versions, absolute paths of a data folder that moved, excerpts cut by an earlier version | `memorive/research/workspace/`: `answer_versions.py`, `answer_saves.py`, `conversation_*.py`, `material_files.py`, `evidence.py` | `test_answer_saves.py`, `test_evidence_index.py` |
| Receipts of a document job that keep absolute paths of a data folder that moved | `memorive/platform/folders/places.py` (`product_now`) | `test_data_review_moved.py` |
| Page layout entries whose layout is known by its recorded path only | `memorive/documents/processing/document_structure/desktop.py` (`_bundle`) | No test |
| Page layouts of research material that do not name their job | `memorive/platform/folders/places.py` (`job_of`), `memorive/research/workspace/material_files.py` | `test_storage_locations.py` |
| Research preferences and briefing settings of earlier shapes, index keys, ranking policies | `memorive/research/`: `common.py`, `briefing/jobs.py`, `discovery/directions.py`, `discovery/work_index.py`, `ranking/research_policy.py` | `test_saved_policy_checks.py` |
| Exam scores of earlier versions: catalogs of every revision, the names scores are filed under, the frozen scorer | `memorive/exams/`: `runner/catalog_validation.py`, `catalog.py`, `analysis_reviewer/core_v1_frozen.py`, `embedding/legacy_executor.py`, `data_anomaly.py` | `test_exam_catalog_revisions_4_to_7.py`, `test_exam_catalog_revision9.py` |
| The profile of an earlier version during an update | `product/desktop/update_maintenance.py`, `product_identity.py`, `tools/import_local_settings.py` | `test_update_maintenance.py` |
| The program as it is registered to start with Windows | `WindowsAutostartManager.renew` in `product/desktop/application_behavior.py` | `test_program_entry.py` |
| The workspace an agent's configuration names by its path, after the data was moved | `workspace_now` in `product/desktop/integrated_agent.py` | `test_agent_workspace.py` |
| An installation in the two folders that were proposed before v2.00, and data an uninstall left there | `Engine.DefaultPlace` in `installer/windows/installation_cross_setup.cs` | No test |

### For code that imports an earlier name

`memorive/desktop/settings/cache_session.py` and `cache_workspace.py`,
`memorive/documents/workflow/analysis_omission.py` and `analysis_revision.py`, and
`memorive/research/knowledge_feedback/canonical.py` forward to where the code is now. The blocks
"names this package offered before" and "names this module exported before" at the end of a package
or module do the same for single names.

## Reading library files from other packages

The library controller (`memorive/documents/library/product_controller.py`) keeps the files that document
processing produced. Other packages use only its public methods:

- `core_artifacts()`: every product file by id, with its kind, job, hashes and library row;
- `read_core_artifact(artifact_id)`: the path and content of a product file, read once; the content
  is checked against the hash the job recorded, so it can be handed on as it is;
- `resolve_core_private_artifact(artifact_id)`: the path of a product file, after checking that the
  file is still the one the job recorded;
- `get_artifact(artifact_id)`: one row as the library page shows it;
- `cached_rows()`: all rows as last refreshed, without asking the jobs again.

The controller's underscore fields can change without notice. If you need something they hold, add a
public method next to these.

## How checks are placed

Data is checked where it enters the app: requests from the window, files read from disk, model and
network replies, imported files, data written by older versions, and before anything is deleted.
Code inside the app does not check the results of other code inside the app again. Readers for data
written by older versions stay, even when no current code writes that form.

A check belongs in the code when you can say what goes wrong without it. Add or keep one for:

- input from outside the app: the window, files a user picks, network and model replies, other programs;
- files on disk that a person or another program may have changed, and data written by older versions;
- steps that cannot be undone: deleting, overwriting, paid model calls, sending data out;
- security boundaries: paths that leave their folder, links and junctions, credentials, private fields
  in exports;
- results compared over time, such as exam scores, which are only comparable when the questions are the
  same ones as before.

Take a check out when it guards nothing outside the program:

- the program checking what it has just computed or written itself: self-hashes, reading back a file it
  just wrote, validating a state it built a moment ago before saving it;
- run-time checks on data that ships with the repository, such as the sample data: tests check that;
- fixed counts and exact field sets ("exactly 9 rows", "no other keys"): a missing field fails where it is
  used, and an extra one does no harm;
- hashes of source or resource files pinned in the code, which break on every edit (the release manifests
  such as `SOURCE_MANIFEST.json` are another thing: `tools/sync_manifests.py` rewrites them and nothing
  checks them at run time);
- fields that state a fixed value instead of measuring it, such as `shell_invocations: 0`;
- the same check at several layers: keep the one nearest the source.

Before taking one out, make sure data written by older versions still reads, and that the error it stopped
does not turn into a silently wrong result further on. If it would, keep the check, or move it to where
the data comes from.

## Inherited behaviour

Much of the app came over from an earlier project. When inherited code plainly does not do what it is
for (it crashes, shuffles, or reads files the repository does not have), the fix follows what the code
was written to do:

1. Read the purpose from the code itself: names, comments, callers, and the page that shows the result.
2. If the purpose is clear, make the code do it: change the one place that is wrong, or add what is
   missing. Do not wrap it in a new check, a fallback or a "skip when missing" branch unless it closes a
   risk named in "How checks are placed", and do not remove the feature.
3. Say next to the code, in a sentence, what it is for and what was wrong before.
4. If the purpose is not clear, leave the behaviour as it is and ask.

Two cases fixed this way in v2.00:

- Inbox order. Files just imported were sorted by their import time read backwards, so every import came
  out in a different order. They now show the newest first (`projection` in
  `memorive/documents/inbox/controller.py`).
- Sample mode (`app.py --desktop-test-mode`, `ProductApi(test_fixture_mode=True)`). It reads made-up files
  that the public repository did not carry, so it stopped at start. The repository now has them; see
  [fixtures/README.md](fixtures/README.md).
