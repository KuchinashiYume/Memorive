# Data files

From v2.00 the user's data lives in plain files; the SQLite databases are an index over them that can be
rebuilt. This page fixes the folder layout, the two kinds of record file, how records are numbered and
referenced, the order of a write and what a rebuild covers. Every kind of data that moves to files uses
these rules and the code in `source/memorive/platform/records/`; no kind invents its own.

The folder policy `contracts/extensions/DesktopFolderManagementPolicy.json` lists the folders below; code
finds a folder by its logical name (`ProfileFolderManager.path_for`), never by spelling the path.

## The data folder

```
<data root>/
  MEMORIVE.json              who this data is: data id, layout version, which program made it
  README.md                  for people and agents: what each folder is, what may be edited by hand
  AGENTS.md                  for agents: what to read first, how to look things up, how to write
  DATA_FILES.md              this page, as the version of memo that started last has it
                             (both written at each start by records/guides.py; README.md in the interface language,
                             AGENTS.md in English; a file without memo's first line is the user's and is kept)

  core_jobs/<job>/artifacts/ the products of a processing job: the folder of the paper it processed
                             (a paper in a storage location on another drive has it there instead;
                             MaterialPlaces.products(job) in memorive/platform/folders/places.py knows where)
    [DOC_7A2F91D0C8E6B145] Sleep and memory/
      [FolderManifest][DOC_7A2F…] Sleep and memory.json   the paper's identity and file list (below)
      [PDF] [RawMD] [CleanMD] [Chunks] [Card] [Analysis] ...   as before, unchanged
      checks/                data.md, data.jsonl, logic.md, logic.jsonl: the job's current checks
      checks/history/        each report as published, <report id>.md and .json (the files the job binds)
      review.jsonl           the user's notes on the card, the analysis and the checks (append only)
      history/               cards and analyses from before a paper was processed again
  library/                   LIBRARY: everything read in that is not a paper
    sessions/                imported AI conversations, one folder each
    web/                     pages the browser extension recorded (later)
    notes/                   snapshots of Obsidian and Zotero notes (later)
    locations.json           the storage locations on other drives
    bibliography.jsonl       each paper's bibliography and short name (paper folders, below)
    card_versions/           each card a paper has had, with its entries (card versions, below)
  projects/                  PROJECTS: one folder per project
    [P-4F2A] Memorive development/
      project.json           identity, bound external folders, settings of the project
      STATE.md               where the project stands (generated)
      conventions.md         the user's conventions (the user's to edit)
      inbox.md               what an agent noted while memo was not running
      inbox_moved.json       the notes carried from an old inbox.md after a move of the data (below)
      materials.jsonl        the material the project uses: one line per change of each one's record
      materials/<id>.jsonl   the excerpts of one material, as answers and knowledge cite them
      work/works.jsonl       the works of the project's working memory
      work/records/2026-11.jsonl   their records, by the month each was first written (all its lines there)
      work/versions/2026-11.jsonl  each version of a work or a record as it was saved
      work/inbox/2026-11.jsonl     notes of inbox.md that an agent wrote down: the notes and the records they became
      knowledge/             confirmed knowledge, one file per entry; history/ for replaced versions
      memory.jsonl           background used in this project only
      chats/[C-…] title/     messages.jsonl; answers/[A-…] v1.md, v2.md …
  global/                    GLOBAL: memory.jsonl and conventions.md used by every project
  ledger/                    LEDGER: redactions.jsonl (what was erased: id, time, reason, no text)
  index/                     INDEX: catalog.sqlite3, BUILD.json; may be deleted and rebuilt
  inbox/ settings/ ui/ workspace/ core_jobs/ ...   as before
```

`ledger/` will also hold other append-only accounts later (`verdicts/`, `suggestions/`, `outcomes/`);
`runtime/`, `trash/` and `extensions/` are reserved names: the policy keeps them free and nothing creates
them yet. Folders that only change their name or place (paper folders to `library/papers/`, `core_jobs/` to
`runtime/` and so on) keep their present names in v2.00.

A paper folder is found through its job, as before; a later version gathers them under `library/papers/`.
Paper folders stay as they are inside. The two reports the library shows as `DataReview.md` and
`逻辑分析报告.md` are `checks/data.md` and `checks/logic.md` in the folder, written again when a newer one is
published; reports published before were saved beside the products as `<report id>.md` and are still read there.
`data.jsonl` has one line for the report and one per finding (each with its rule), written whole like `[Chunks]`. A data report
from v2.10 on (`LiteratureDataReport-v2`) also holds `numeric_review`: the automatic checks the task froze from the settings
(`workflow_config.numeric_review_policy`: sources, limit, rule and format versions), the fixed limits, the source of each rule
(an automatic source or `SUBMITTED`, bound to the paper in the inbox), and per source whether it was on and how many rules it
found, how many of those a rule bound by hand with the same id took the place of, and how many it chose, completed and left
out by the limit. Reports before it, and the card-gap rechecks of those, have no such field and are read as they are. A note of the user on a
finding is a line of `review.jsonl` (written before its row in the review database); the review service's start
gives the database the notes the files hold and writes the files for notes only the database holds. When the review database is lost, the start first makes the review job of each document job again (from the job's own snapshot) where `checks/history/` holds its reports, takes each report whose `report_sha256` holds, and the current one `data.jsonl` / `logic.jsonl` names; a location offline is looked at again at the next start.

## Names of folders and files

A folder or file that holds one record is named `[<label>] <title>`. The label is for people: a kind
prefix, a hyphen and the first four characters (Crockford base32) of the SHA-256 of the record's id,
for example `[P-4F2A]`. When two labels collide in the same folder, the later one takes six characters,
then eight. The id itself is written inside the file (`id` in `project.json`, in the header, in each line),
and the catalog finds a record by its id, never by its path. A name is chosen once: renaming a project
changes `project.json`, not the folder.

Titles go through `memorive/platform/naming.py` like paper titles. A full path stays within five levels
below the data root.

| Kind | Prefix |
| --- | --- |
| project | `P` |
| chat (research conversation) | `C` |
| answer | `A` |
| knowledge | `K` |
| work | `W` |
| work record | `R` |
| memory | `M` |
| imported session | `S` |

## Ids

- **Ids that exist are kept as they are.** A record that is already in the database keeps its id (`default`,
  `thread…`, `fb_…`, `mem_…`, a paper id like `DOC_7A2F91D0C8E6B145`). Writing the same old record to a file twice
  gives one record, because the id is the same.
- **A new id** in v2.00 is made as before: a prefix of the record's kind and a random UUID in hex
  (`store.uid`): `project_…`, `chat_…`, `msg_…` (a message, and an answer), `fb_…` (knowledge), `mem_…` (memory).
  A work is `work_` and twelve hex characters, its records `<work id>-r<n>` (`work_3f2a9c1d0b7e-r4`).
  Two computers do not make the same one. The prefixes `P`, `C`, `K` … in the table above are only for the
  labels in folder and file names.
- **Readers take every form.** `records.ids.new_id("K")` makes the form a later version may write, the prefix,
  a hyphen and a ULID (`K-01JDK3M8Q2…`); the files of v2.00 hold the forms above. A reader treats an id as a
  name: it does not take the kind or the time from it (they are in `kind` and `at`).
- Ids hold no line break and no `#` or `@`; ids that are kept may hold other characters (`default:doc_…:3`).
  A reference can name an id of `A–Z a–z 0–9 . _ : -`.

## References

A reference to another record is `<id>`, optionally followed by `#<part>` and `@<version>`:

| Reference | Means |
| --- | --- |
| `DOC_7A2F91D0C8E6B145#c0042` | chunk `c0042` of the paper `DOC_7A2F91D0C8E6B145` |
| `chat_3f2a…#msg_9b1c…` | a message of a conversation |
| `msg_9b1c…@2` | version 2 of an answer |
| `fb_91c0…` | a knowledge entry, as it is now |

`#` and `@` never occur in ids, so a reference splits without ambiguity (`records.ids.parse_ref`).
References are written where they are used (`basis`, `replaces`, a citation); the catalog keeps them in
both directions, so it can say what a record rests on and what rests on it.

## Line records

Append-only data is kept as one JSON object per line: work records, memory, the user's review notes,
the ledger, a chat's messages.

```
{"at":"2026-11-27T10:12:03+08:00","basis":[{"quote":"use the second way","ref":"chat_3f2a…#msg_9b1c…"}],"by":{"as":"agent","who":"codex"},"id":"<id>","kind":"decision","replaces":null,"revision":1,"schema":1,"text":"use the second way"}
```

The example is the shape every kind of line takes: every line and every file record has `schema`, `at` and
`by`. A line memo writes for its own part (a material, its excerpts, a conversation's lines, an import) has
`{"as": "program", "who": "memo", "version": "2.00"}`; a user's message in a conversation has
`{"as": "user", "who": "user"}`, and its `at` is when the message was written. A work record of v2.00 has these fields instead: `id`, `kind`, `schema`, `schema_version`, `revision`,
`updated`, `project`, `work_id`, `number`, `version`, `text`, `source`, `applies` and `action` (filled for a
convention), `evidence`, `first_at`, `first_by`, `at`, and `by` as `{"client_id": …, "name": …}`; it has no
`basis` or `replaces`.

| Field | Meaning |
| --- | --- |
| `id` | the record's id |
| `kind` | what the record is (`decision`, `memory`, …) |
| `schema` | the version of this kind's format, an integer |
| `at` | when it was written, ISO 8601 with the offset |
| `by` | who wrote it: `{"who": …, "as": "user" / "agent" / "program"}`, and a program's version when a program wrote it |
| `basis` | what it rests on: a list of `{"ref": …}`, optionally with `"quote"` |
| `replaces` | the id of the record this one replaces, or `null` |
| `revision` | the record's revision in the database, when the record has one there |

A kind may add fields; it never removes or renames one (a new meaning gets a new field and a higher
`schema`). Values the program already uses stay as they are: a status of `review_pending` is written as
`review_pending`, not translated into another word.

- UTF-8 without a byte-order mark, LF line ends, keys sorted, no spaces between tokens.
- **Changing a record is writing it again.** The later line with the same id is the record as it is now;
  the earlier lines stay. A line replacing another record names it in `replaces`. When two lines both
  replace the same record, both stay and the catalog lists them as a conflict for a person to decide.
- One append writes one whole line and flushes it to disk before the write counts as done. A last line
  without its line end was cut off by a crash: readers skip it and report it, and the next append first
  cuts it away. A line in the middle that is not valid JSON is reported, never silently dropped.
- **Split by month** (`2026-11.jsonl`, `records.lines.month_file`): a work's records in `work/records/`, by
  the month the record was first written (`first_at`), so every line of a record is in one file and its last
  line is the record now; the versions in `work/versions/`, by the month each version was saved (`at`); the
  imports in `library/sessions/runs/`, by the month of the import. The other line files are one file each, written on: `memory.jsonl` (in a project and in
  `global/`), `materials.jsonl`, `records/<kind>.jsonl`, `ledger/redactions.jsonl`, a chat's `messages.jsonl`.
  A reader takes a folder of month files and a single file alike.
- **Erasing.** When the user has something forgotten or erased, its text must not stay in any line. This is
  the one case where a line file is rewritten: the whole file is written again (temporary file, then moved
  over) with that record's text fields emptied in every line, a line is appended that marks it erased, and
  `ledger/redactions.jsonl` gets a line with the id, the time and the reason, never the text.
  In the research workspace the transaction that forgets calls `Store.forgetting`: every record it changes keeps
  no earlier line in its file, and the copies of the database kept aside (the backup made before the first
  export, and damaged databases a rebuild moved aside) get those rows as the transaction left them, nothing
  else, and are then vacuumed. Every write zeroes the pages it frees (secure_delete), and the first start
  that exports old records makes the backup without free pages and vacuums the database once, so text freed by
  earlier versions does not stay in free space either. A copy that cannot be opened keeps what it held and is
  reported at every start, so the user can delete it.
  A forgotten conversation also takes the sentences that knowledge drafts copied from its answers: a draft keeps
  which version of which answer it was taken from, and its knowledge file is written again without them.

## File records

Data that is one record per file (knowledge, an answer version) is a header and a body:

```
---
id: "fb_91c0…"
kind: "knowledge"
schema: 1
status: "active"
revision: 3
by: {"as":"user","who":"user"}
at: "2026-11-27T10:12:03+08:00"
basis: [{"quote":"12% lower","ref":"DOC_7A2F91D0C8E6B145#c0042"},{"ref":"A-01JDK…@2"}]
review_due: "2027-05-26"
---
Subjects who slept less than six hours scored 12% lower on the working memory task. It holds for …
```

- Each header line is `<key>: <value>`, the key in `a-z 0-9 _`, the value one line of JSON. JSON on one
  line is also YAML, so Obsidian shows the header as properties, and memo reads it without a YAML library.
- The body is Markdown, UTF-8, LF. In a knowledge file it is written from the header (title, claim, scope,
  limitations) for reading, and nothing reads it back: an edit there changes nothing, and the next write of
  the entry replaces it. Knowledge is worded again in Memorive, as a revision that a person confirms.
- Every state of a record is a file, drafts and rejected ones too; `status` says which.
- A file is written whole: a temporary file in the same folder, flushed, then moved over the old one.
- When a newer version replaces a record that has its own id, the old record's file moves to `history/`
  next to it, unchanged. Its id stays findable through the catalog.

## Paper folders

`[FolderManifest]…json` is the paper's identity card (`unit.json` in the plan; the name stays).
`DesktopDocumentFolderManifest-v2` adds to v1:

| Field | Meaning |
| --- | --- |
| `unit_id`, `unit_kind` | the paper id again, and `paper` |
| `source` | where the original is: `{"held_by": "memo"}` for a copy memo keeps; for Zotero or Obsidian `{"held_by": "zotero" / "obsidian", "item": …, "path": …, "sha256": …, "bytes": …}` |
| `files[].made_by` | `{"job": …}`: the job that wrote the file; the job's own records say which steps and versions made it |

An original held by Zotero is looked for at `path`; when it is not there (renamed or moved in Zotero), where the last Zotero sync puts the attachment with the same `library` and `attachment` keys. Either file counts only with the same `sha256`; other bytes there mean the source changed, nothing there means memo gives the text it kept.

v1 manifests are still read; a v1 manifest means `source` `{"held_by": "memo"}`.

A paper's id is `DOC_` and the first 16 hex characters of its original's SHA-256 (`naming.paper_id_of_source`).
It never changes, and the folder is named `[<id>] <title from the file name>`. People read the paper's short name
instead, `<family name><year> <short title>`, for example `Kim2021 Sleep and memory` (`naming.short_name`). The
family name is the first author's as Zotero holds it, compound, accented or Chinese, or an institution's one-field
name. The year is the first four-digit year of the publication year, else of the item's date. The short title is
Zotero's Short Title, else the title before its subtitle, at most 60 UTF-16 units. Without a family name or a year
the short name is the short title alone; a paper that came without a bibliography has a short title of its file
name.

`library/bibliography.jsonl` keeps them, one line record per change (`documents/library/bibliography.py`; kind
`paper_bibliography`, the id the original's SHA-256 in capitals): the title, Zotero's creators, the year, the DOI,
Zotero's library, item and attachment keys, the Short Title, the short name made from them, and
`edited_short_name` when the user renamed the paper in the library (`library.rename_paper`). A later sync keeps the
user's name; renaming to "" removes it. The last line of an id counts, and a sync that changes nothing writes no
line. Folder and file names do not follow the short name in v2.00.

## Analyses asked of a card

A question asked of a paper's delivered card (`documents/workflow/card_analysis.py`) is a task of its own, plan
`{"version": 2, "kind": "analysis_for_card"}`, steps 06, 07, 08 and the human review 09. It reads the card and the chunks the card's task
delivered, copied into its own job folder (`core_stages/card_analysis_input/`) and checked against their hashes; it
writes nothing of the card's task.

Its job's `resolved_task_input.card_analysis` (`MemoriveCardAnalysisInput-v1`) is what it was frozen with:

| Field | Meaning |
| --- | --- |
| `user_question`, `question_origin` | the question as the user typed it, any language; `user` |
| `card_ref` | the card: `source_sha256` (the original), `job_id` (the card's task), `artifact_id` `core-card`, `sha256` |
| `source_ref` | the chunks: `job_id`, `source_sha256`, `chunks_ref` `{artifact_id: core-chunks, sha256}` |
| `locators` | where the card's task bound the two files |
| `card_task_embedding` | how the card's task embedded its chunks; 06 uses the vectors only with the same embedding today |
| `original_at_request` | whether the original could be opened when the question was asked: `PRESENT`, `MISSING`, `CHANGED`, `OFFLINE` |
| `request_key` | the asker's namespace and request id; the same key gives back the same task |

Its `worker_result.json` has `plan_version` 2, `card_ref` (the card it was made from) and one entry in
`analysis_versions`: `job_id`, `artifact_id` `core-analysis` and `sha256` of the delivered analysis (the revised one
when 08 revised it), `based_on_card`, `user_question`, `output_language`, `context_ref`, `judgment_ref` and
`human_review_ref` (the context pack, the check and the review package delivered with it), `checks` and
`source_scope`. `source_scope` is what was read:
`sent_blocks` (each block sent to the analysis model, with its member chunks, section and pages), `retrieval` and
`source_chunks_reason` (why the chunks alone were used), what 06 left out, and `checked_chunk_ids` (what 08 checked).
Tasks of the full plan write the same entry for their own analysis, without the question fields.

Its products are `core-context-pack`, `core-analysis`, `core-judgment-review` and `core-human-review` (the review
package of this analysis; the card task's package is of the card); there is no folder manifest (the paper's folder
is the card task's).

The library's `paper_review_state.json` keeps the review of each such analysis apart, under `subjects`, keyed
`analysis:<job>:<sha256>`: the file opened, when, and when confirmed. The paper's own receipts in `versions` are as
before; programs before v2.10 read the file and write `subjects` back unchanged.

An app's request through a connection (`memo.job_submit` kind `analysis_for_card`) is a `connector_action` with
`card_ref` and `source_ref`; the desktop keeps what it saw of the task in its `observation` (task, state, the analysis
and its version record), which `memo.job_status` gives. The document's `processing.card_analysis_refs` holds the card
and chunks of its delivered task, as `memo.outputs` gives them.

## Card versions

From v3.00 each card a job delivers for a paper is a version of the paper, and the card's entries (the research
question, each key number, each limitation and so on; `documents/card_distillation/entries.py`) keep their ids from
version to version (`documents/library/card_versions.py`). The paper folder and the job's products stay as they are;
the versions are kept in the library:

```
library/card_versions/<SHA-256 of the original, lower case>/
  paper.json                   the versions published for the paper, and the current one
  paper.json.lock              held while a version is registered or made current, by every process
  v/<card_version_id>.json     one version: its card, parent, chunks, entries and analyses
  v/<card_version_id>.card.md  the card's bytes as delivered
```

`paper.json` (`record_schema_version` 1): `source_sha256` (as the job recorded it, upper case), `paper_id` (the
paper's library row), `versions`, oldest first (`card_version_id`; `revision`, the number shown, "version 2";
`job_id`; `card_sha256`; `parent_card_version_id`; `published_at`, local time with its offset) and `current`
(`card_version_id` and `card_ref`, or null; with `chosen`, `adopted` or `restored`, and `chosen_at` when a person made
it current). It is written only when a version is registered or a person makes another version current, so whether
the current card can be read is worked out when asked and never kept. A version a person made current is what the
library's card view shows, and what a project that holds it reads; the next card delivered becomes current as before
(`documents/library/card_current.py`).

A version's record has `card_ref` as the job's `worker_result.json` has it (`source_sha256`, `job_id`, `artifact_id`
`core-card`, `sha256`), `parent_card_version_id`, `chunks_ref` (the job's `core-chunks`), `projection_version`,
`card_schema_version`, `card_language`, `title`, `card` (the card's own state), `entries`, `not_extracted` (the
parent's entries this version does not keep), `analysis_versions` (the analyses made from this card, as their tasks
recorded them) and `registered_by` (`delivery` or `legacy_backfill`). Each entry has its `entry_id`, its `evidence`
(one place per anchor in the chunks the card was made from: chunk, page, section, table, row, column, the table's
caption as its condition, and ranges in the chunk's text in code points, start included, end excluded) and its
`lineage` (the parent's entry whose id it keeps and on what ground, which places matched, and the parent's entries it
may correspond to, with the reason). From card schema 7 an anchor of a list field names the items it supports
(`items`), and each comparison has anchors of its own: an item's places are those of the anchors that name it, or
when none does, of its field's anchors that name no item. A card of schema 6 or older is read as it was written: each
item of a list has all its field's anchors and a comparison has none, and registering it again gives the same ids.

`card_version_id` is the SHA-256 of the card reference as canonical JSON, both hashes in lower case: one job's card
delivered twice is one version, two jobs are two versions even when their cards read the same. `entry_id` is a
UUIDv5 (namespace `21502380-0226-5c76-9af4-d86ad1e65ab4`) of the version and field path an entry first appears in; a
later version that keeps the entry keeps the id, and only the stored id is read after that. `revision` comes from
`paper.json` alone and is no part of a reference; an entry is referred to by `paper_id`, `card_version_id` and
`entry_id`. An entry keeps its id only from the version that was current when its card's job started, and only when
it and one entry of that version are each the only one in the same place: a key number in the same cell of the same
table, with the same value, unit, sample and statistics and a caption on the table; a text entry quoting the same
passages (page, section and quote, whatever the chunks are numbered). Any other entry gets a new id. Another original
is another paper.

The document worker registers a job's card once the job has succeeded (`documents/workflow/worker.py`), with the
version current when the job started as parent (kept in `core_jobs/<job>/card_version_parent.json`), and makes it
current; an analysis asked of a card is added to that card's version. Under the lock the list is read again and a
card already listed stays as it is, so a wrap-up run again after a restart moves nothing back. The version's files are
written first and `paper.json` last, each replaced whole; a registration cut off before `paper.json` leaves files
nobody reads, written again by the next registration of that card. A registration that fails leaves the job
succeeded and runs no model again: the worker's receipt has `entry_registration` `pending_recovery` with the reason,
and the log `制卡成功，条目登记待恢复`.

The library registers the cards made before v3.00 and those a failed registration left (`product_controller.py
register_card_versions`): once at the first normal start (`library/card_versions_registered_v1.json` in the
desktop's state folder says it ran) and at each refresh of the library page, never when a paper is opened or an Agent
reads. Cards are read from the jobs' products and checked against their hashes, oldest first, with no model. A card
made before v3.00 has no parent and new entry ids; it becomes current only when it is the card the paper row shows and
the paper has no current version. A card in a storage location that is not connected waits for a refresh after the
location is back.

A card an Agent hands back (`memo.card_draft_submit`, `research/workspace/card_drafts.py`) is a `card_draft` record of
its project, one per client and `request_id`: the materials read with their hashes, the range checked, the card, and
the state (`RECEIVED`, `LEAD`, `RECHECK`, `ADMITTED`, `FAILED`) with its gaps. Once admitted it is a version like the
others, registered by `agent_draft` (`documents/library/agent_cards.py`): its card reference names the draft as its
job, its chunks reference names the task whose text it was checked in, its parent is the version the Agent started
from or else the current one, and it does not become current when admitted. The files of its admission (the chunks
read, the card, the receipt `04_05_review_admission.json` with `card_check` `NOT_RUN`) stay in
`card_drafts/<draft id>/` of the research workspace. A person's adoption is kept apart in `paper_review_state.json`
under `subjects`, keyed `card_version:<SHA-256 of the original>:<card_version_id>`. Adopting it makes it the paper's
current card (`chosen` `adopted`) and adds its card, copied from `v/<card_version_id>.card.md`, to the draft's project
as a card material whose job is the draft; the draft record then has `adopted_at` and `material_id`. The card it
replaced stays in the history and can be made current again (`library.restore_card_version`).

### Notes beside entries

A person's note beside a card entry (批注) is a record of the project it was written in, in the research workspace:
`records/entry_note.jsonl` in the project's folder, one line per change, the last counting
(`research/workspace/entry_notes.py`). Its body (`schema_version` `MemoEntryNote-v1`) has `source_sha256` and `project`; `written_on`,
the entry it was written beside as that version has it (`card_version_id`, the version's `revision`, `entry_id`,
`field_path`, `kind`, `raw_value`, `anchors`, `evidence`); the person's `text`; `link`, the entry it belongs to now
(`card_version_id`, `entry_id`); `relinks`, each time the person linked it to another entry (`from`, `to`, `at`, `by`);
and `written_at`, `edited_at`. A version shows a note beside the entry with the id of its link, or else of an entry it
was linked to before; with none of those ids the note waits to be linked again by hand. Nothing in a card version,
the card entry index or the search index takes a note's text, and no Agent method returns it. The kind is new in
v3.00: there is no older form to read.

## Search preferences

A project's search preferences are `records/paper_search_preference.jsonl` in its folder
(`research/workspace/search_preferences.py`): the body has `fields`, only those the project chose of `paper_limit`,
`excerpts_per_paper`, `preset` (a ranking preset's id) and `use_recent_interests`, with `changed_at` and `by`
(`client_id` and `name` of an Agent, or `desktop`). A field it does not have is inherited. Each change is a line of
`records/paper_search_preference_change.jsonl`, id `<project>:<revision>`: `of` (the project), `fields`, each changed one with `before`
and `after` (null: inherited), `by`, `at`, `preference_revision` (the record's revision it made), `undoes` (the id of the change it sets back) and `reason`
(`weights_edited` when the project's ranking weights changed, its own or the global ones again, and took a preset's place). The kinds are new in v3.00.

## The order of a write

memo's service is the only writer. A change is written to its file first and to the database after;
reads keep going through the database. If the program stops between the two, the next start brings the
database up to the files.

In the research workspace this is done in one place, `Store` (`research/workspace/store.py`): a kind listed in
`research/workspace/file_kinds.py` has its files written whenever `Store.put` changes it, just before the
transaction commits, and a failure there rolls the transaction back. Such a kind is deleted with
`Store.delete`, never with a DELETE of its own, or the next start would bring it back from its files.
If any file of a transaction cannot be written, or the commit fails, the files it had written are put back as
they were. A transaction that writes several records first leaves a note of them in `unfinished-writes/` next
to the database and removes it after the commit; a start that finds a note takes that write whole when all of its
files are written and undoes it whole otherwise (each record's files as the database has it), so a crash in its
middle never leaves half of it. A row is deleted at start only when the files say so: its files hold a deletion of it (a line marking it
deleted), or the file the catalog lists for it is gone (a deletion that stopped before its commit, or a file
deleted by hand). A file that is there but cannot be read (damaged by hand, or held by another program) deletes
nothing and is not overwritten; it is reported, and while any file cannot be read no row is deleted at all.

Records from before their kind was kept in files are exported at the first start: their files are written
with the ids and revisions they have, so exporting twice gives one record. Before that first export the
database is copied once to `research_workspace_v1.before-files.sqlite3` next to it, a frozen backup that
nothing writes to afterwards.

Files that the database already points to elsewhere (for example the confirmed knowledge texts in
`workspace/feedback_artifacts/`) stay where they are. Paths are written as they are now:

- A knowledge file's header names its text by the path relative to the data root (`note`).
- The lines of `materials.jsonl` keep the paths the database recorded, which are absolute. When the data
  folder was moved as a whole (a backup restored, another drive), the program finds each file at the same
  place below the folder of the same name and compares its hash (`MaterialFiles._here`). An original in the
  user's own folders (`kind` `source`) is read where it was recorded.

## What is kept in files

In the research workspace (`research/workspace/file_kinds.py` registers them):

| In files | Where |
| --- | --- |
| projects | `projects/[P-…] name/project.json` |
| the material of a project and its excerpts | `materials.jsonl`, `materials/<id>.jsonl`; a material's line names the set of excerpts it goes with (`excerpts`) and the excerpt file names its set in its first line, written after the line: a material whose new excerpts a crash kept from being written is read as the line of the set its file holds |
| knowledge in every state, background memory | `knowledge/`, `memory.jsonl`; `global/memory.jsonl` |
| the project's research topic and its earlier versions; the user's corrections of a document's metadata and their history; ranking weights and their history; the project's search preferences and their changes; connections to Zotero and Obsidian; the user's notes beside card entries (card versions, above); the card drafts Agents handed back | `records/<kind>.jsonl` in the project's folder, or in `global/records/` for a record of no project |
| the project's working memory: works, their records, the versions of both | `work/works.jsonl`, `work/records/`, `work/versions/`, `work/inbox/` (the notes of `inbox.md` and the records they became, kept before `inbox.md` is emptied; filing the same notes again gives those records); the last line of an id counts, a line with `deleted` only undoes a write a crash stopped; `STATE.md` is made from them after each update has committed, `conventions.md` is written once and then left to the user; `inbox.md` too, except that memo empties its notes once an agent has filed them and adds notes carried from an old `inbox.md` after a move |
| imported AI conversations (the archive of the session library; its SQLite file is their index) | `library/sessions/[S-…] title/`: `session.json`, `messages.jsonl` as they are now (written whole at each import, like `[Chunks]`), `revisions.jsonl` with every version an import brought; `library/sessions/runs/<month>.jsonl`, one line per import. A conversation's new versions are written first and `session.json` last (it says how many versions there are, `revisions`); at start a conversation a crash left half written gets its files again from the database. `library/sessions/import-unfinished.json` names the conversations and runs of an import while its files are written: one not all written when the program stopped is undone whole at the next start, one all written is taken whole |
| the storage locations on other drives, which job's products are in which, and moves and clean-ups not finished (the register `core_jobs/storage.sqlite3` is its index) | `library/locations.json`, written whole with each change |
| the user's notes on the findings of the checks (the review database is their index) | `review.jsonl` in the paper's folder |

Not in files, on purpose: the workspace's settings and the agent clients' registrations (settings); jobs and
the state of running work (connector jobs, stages, previews, write-backs, folders waiting to be removed, what an
agent's host found when it last loaded Memorive);
what is fetched or computed again (metadata observed for a DOI, card fields indexed for search, rankings,
coverage probes); markers of earlier upgrades; interests drawn from the event log; and everything a temporary
conversation leaves, which ends with it.

The library keeps each paper's bibliography and short name in `library/bibliography.jsonl` (paper folders, above),
and each paper's card versions in `library/card_versions/` (card versions, above).

## Outside the data folder

A project can be bound to folders of the user's own (a code repository, the working folder of a paper;
`research/workspace/project_folders.py`). Memo writes there only:

```text
  .memorive/project.json   the project's id and name, and the paths of its memory folder, STATE.md,
                           conventions.md and inbox.md
  .memorive/.gitignore     `*`: Git leaves .memorive/ out of any repository, also one made after the binding
  AGENTS.md                a short part between the lines <!-- memo:begin … --> and <!-- memo:end -->
```

The same part goes into the folder's `CLAUDE.md` (or `.claude/CLAUDE.md`, `CLAUDE.local.md`) when it has
one, with an import of `.memorive/project.json`. Claude Code reads `AGENTS.md` only where there is no `CLAUDE.md`
in the folder or above it, so memo makes one only where a `CLAUDE.md` above the folder (a repository's) is in the
way already. The part names no path of the computer, and `.memorive/.gitignore` keeps
the link out of Git, so a repository carries neither local paths nor anything of the memory. What is outside the
two lines is never changed. After the data folder moved (another drive, a portable copy, a new drive letter, also
of a bound folder on the data folder's drive), the next start writes the link again with the new memory folder;
`folders` in the row keeps the data folder each binding follows (`data_root`). Notes an agent left in the old
`inbox.md` are added to the new one under a line naming where they came from, each once: `inbox_moved.json` keeps
which paragraphs were carried, also after memo has emptied the inbox. The old files stay, and the old `inbox.md` is
looked at again at each start while it is there. Each change a binding or an unbinding makes is shown before it is written; the
project's `project.json` lists its folders (`folders`).

## Rebuilding

Rebuilding from files recreates `index/` and, in the databases, the rows of every kind that is kept in
files. Settings, jobs, logs and the agent clients' registrations are not data files: a rebuild leaves them
as they are. The rebuild is built next to the index in use and replaces it only when it is complete.

After a rebuild the projects, their material, the records and their revisions, every version, every status,
every reference and what each agent may reach are the same as before, and no record appears twice.
Vectors are made again only with the model that made them; vectors of a cloud vector model may not be
remade offline.

When the research workspace's database itself is lost and made again from the files, what is not in files
is gone with it: the agent clients' registrations and what each project lets them reach (register and grant
them again), settings, jobs and the state of running work. A paper brought in through a connection (Zotero,
Obsidian) gets back the part of its document's row that reading its excerpts needs, from its material's
`source_binding`; the next preview of the connection brings the whole row in again. Its excerpts read as
before, and a changed file in the app still makes them stale. For a paper brought in before the binding kept
the file's hash, only the excerpts' own files are checked until that preview.

`index/BUILD.json` holds the layout version and the time of the last full rebuild.
