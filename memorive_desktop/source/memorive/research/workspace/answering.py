"""How a queued research question is answered. AnswerVersions.enqueue() freezes the model choice, answer
style, memories and topic in a QUEUED job; the worker pool runs answer_job:
- start: RUNNING, unless cancelled or closing
- gather_evidence (or reuse_evidence_of_retried_answer): search words, search, model context
- build_request: answer schema bound to the excerpt ids, context checked, prompt
- ask_model: desktop.py's functions (settings.research_chat_freeze / research_chat_execute), or the
  excerpt list without a model
- save_answer: conversation, answer version, knowledge draft, progress and interest signal in one
  transaction
- record_failure: ERROR, or CANCELLED
Cancel marks the job CANCELLED at once and checkpoints stop it; a running model call goes on, and
save_answer drops its result but keeps its usage (late_usage).
Restart (recover=True): QUEUED and RUNNING jobs become INTERRUPTED. One whose model call had finished
runs these steps again with the result the settings service kept, nothing sent again, from
sent_request (the evidence and prompt it was sent with); a job from before sent_request was kept
searches again.
"""
from __future__ import annotations

import copy
import re
import time

from memorive.platform.language import freeze as freeze_language
from memorive.platform.language.text import choose

from memorive.research.workspace import answer_coverage, answer_versions, search_words
from memorive.research.workspace.answer_versions import MAX_SELECTED_MATERIAL
from memorive.research.workspace.evidence import checking_each_file_once
from memorive.research.workspace.store import digest, now, packed, uid
from memorive.research.workspace.topic import topic_share

# What the question asks for, in Chinese, English or Japanese. A comparison may draw on one paper (methods or results inside it);
# two papers are required only when the question explicitly asks across documents.
COMPARISON = re.compile(r'比较|对比|异同|差异|张力|矛盾|冲突|比較|比べ|対比|差異|相違|食い違|衝突|compare|comparison|differ|tension|conflict', re.I)
CROSS_DOCUMENT = re.compile(r'跨篇|跨文献|不同文献|两篇|多篇|这些研究|这些文献|这些论文|2本の(?:論文|文献|研究)|複数の(?:論文|文献|研究)|これらの(?:研究|文献|論文)|文献間|論文間|between\s+(?:the\s+)?(?:papers|documents|studies)'
                            r'|across\s+(?:papers|documents|studies)', re.I)
# Added when some excerpts are the reader's own.
READERS_OWN = ("\nAn excerpt whose material is note or annotation holds the reader's own words; of an annotation, the highlighted "
               "part is the paper's. Say whose words they are, and do not present the reader's view as a finding of a paper.")
KNOWLEDGE = re.compile(r'回流|保存.*知识|整理.*结论|知識に保存|保存.*知識|結論をまとめ|残せる結論|結論を残|save.*knowledge', re.I)
# Discussion depth is not a reason to hand off; only a concrete request for external or long-running work is.
HANDOFF = re.compile(r'^(?:请|帮我)?(?:交给|转交).{0,16}(?:Agent|智能体)|^(?:请|帮我)?(?:持续|自动|跨应用|跨仓库).{0,24}(?:执行|运行|抓取|监控)'
                     r'|^(?:please\s+)?(?:hand off|delegate).{0,24}agent|^(?:please\s+)?(?:continuously|autonomously).{0,24}(?:run|execute|monitor)',
                     re.I)
LIVE = {'QUEUED', 'RUNNING'}
FOUND_EXCERPTS, FOUND_PER_DOCUMENT = 24, 6  # how many excerpts a search gives an answer, and of one document
LISTED_EXCERPTS = 8  # how many are listed when no model answers


def answer_job(workspace, job_id, question, artifact_ids, received=None):
    AnswerJob(workspace, job_id, question, artifact_ids, received).run()


class AnswerJob:
    """One research question being answered. Each step keeps what later steps need, listed below."""

    def __init__(self, workspace, job_id, question, artifact_ids, received=None):
        self.ws = workspace
        self.store = workspace.store
        self.job_id = job_id
        self.question = question
        self.artifact_ids = artifact_ids
        # After a restart: (model snapshot, the result the settings service kept for it), used in place
        # of the model call (ResearchWorkspace.finish_answers_received_before_restart).
        self.received = received
        self.started = time.monotonic()
        # Set by start:
        self.job = None              # the job record, now RUNNING
        self.thread = None           # the conversation the answer goes to
        self.settings = None         # model settings frozen with the question
        self.request_context = None  # language, answer style and answer path, frozen with the question
        # Set by gather_evidence, or by reuse_evidence_of_retried_answer when answering again:
        self.search = {}             # what the index search reported: words, receipts, warnings (not its results)
        self.intent = None           # 'question', 'comparison' or 'knowledge' (question_intent)
        self.context = None          # everything the model is shown (model_context)
        self.summary = None          # older conversation turns, shortened
        self.refs = None             # the excerpts in the context
        self.admitted = None         # their ids: an answer may cite only these
        self.coverage_snapshot = None  # how far the excerpts cover the question; saved with the job
        self.evidence_context = None   # question, coverage, excerpts kept and read; saved with the answer
        # Set by build_request:
        self.response_schema = None  # the answer format, bound to the excerpt ids
        self.prompt = None           # what the model is sent
        self.no_material = False     # no excerpt was kept: the reply is made by no_material.py
        self.excerpt_count_corrections = []
        self.passage_reference = None
        self.no_material_record = None  # what the page shows of such a reply (the message's no_material)
        # Set by ask_model and check_answer:
        self.value = None            # the model's reply as returned
        self.text = None             # the answer text that is saved
        self.citations = None        # ids of the excerpts the answer cites
        self.engine = None           # the model's name, or 'evidence_only' without a model
        self.handoff = None          # whether the question asks to hand the work to an agent
        self.usage = {}              # what the model call used; kept even when the job fails
        self.tries = 0               # how often the model was asked until it gave this answer

    def elapsed_ms(self):
        return round((time.monotonic() - self.started) * 1000)

    def checkpoint(self):
        """Stop here when the job was cancelled or removed, or the workspace is closing."""
        row = self.store.get('job', self.job_id)
        if self.ws.closed or not row or row.get('cancel_requested'):
            raise ValueError('RESEARCH_CANCELLED')

    def run(self):
        try:
            from memorive.research.workspace.answer_conversation import run_if_requested
            # A request to work on an earlier conversation is answered by answer_conversation instead.
            if not self.ws.job_status(self.job_id).get('retry_of') and run_if_requested(self.ws, self.job_id, self.question):
                return
            from memorive.models.scheduling import TASK_CATEGORIES
            with TASK_CATEGORIES.enter('RESEARCH_CHAT', checkpoint=self.checkpoint):
                if not self.start():
                    return
                if self.job.get('retry_snapshot'):
                    self.reuse_evidence_of_retried_answer()
                elif self.received and self.job.get('sent_request'):
                    self.reuse_evidence(self.job['sent_request'])
                else:
                    with checking_each_file_once():  # a source file is hashed once, not once per excerpt
                        self.gather_evidence()
                self.build_request()
                self.ask_model()
                self.save_answer()
        except BaseException as exc:  # noqa: BLE001 - every failure ends the job
            self.record_failure(exc)

    # --- 1. start ---------------------------------------------------------------------------------

    def start(self):
        """Mark the job RUNNING. False when it is gone, cancelled, already finished or the workspace closes."""
        if not self.store.get('job', self.job_id):
            return False
        with self.store.tx() as db:
            job = self.store.get('job', self.job_id, db=db)
            if self.ws.closed or not job or job['status'] not in LIVE or job.get('cancel_requested'):
                return False
            self.job = self.store.put('job', self.job_id, job['project'], dict(job, status='RUNNING'), db=db)
        self.thread = self.ws.versions.generation_thread(self.job)
        self.settings = dict(self.job.get('model_settings') or self.ws.settings())
        if 'memory_snapshot' in self.job:
            self.settings['_memory_snapshot'] = self.job['memory_snapshot']
        # Frozen with the question; it is part of the model context and of the saved answer.
        self.request_context = {
            'language_context': copy.deepcopy(self.job.get('language_context') or freeze_language()),
            'answer_style': copy.deepcopy(self.job['answer_style']),
            '_thread_scope': digest(self.thread['id']),
            '_answer_path': {'ids': [m['id'] for m in self.job.get('parent_path', [])],
                             'hash': self.job.get('parent_path_hash')},
        }
        return True

    # --- 2. evidence ------------------------------------------------------------------------------

    def reuse_evidence_of_retried_answer(self):
        prior = self.job['retry_snapshot']
        self.reuse_evidence(prior)
        self.ws.versions.validate_retry_topic(self.job, prior, self.context)

    def reuse_evidence(self, prior):
        """Take the evidence and context of an earlier request: the earlier answer's when answering again,
        or this job's own sent_request when a result received before a restart is saved."""
        self.context = copy.deepcopy(prior['context'])
        self.summary = copy.deepcopy(prior['summary'])
        self.refs = copy.deepcopy(prior['refs'])
        self.search = {k: copy.deepcopy(v) for k, v in prior['search'].items() if k != 'results'}
        self.intent = prior['intent']
        self.coverage_snapshot = copy.deepcopy(prior['coverage_snapshot'])
        self.evidence_context = copy.deepcopy(prior['evidence_context'])
        self.admitted = {r['id'] for r in self.refs}
        # As gather_evidence builds it: an agent job's context names the agent task, whatever the question's intent.
        self.context.update(self.request_context, task_intent='agent' if self.job.get('kind') == 'agent' else self.intent)

    def gather_evidence(self):
        question, project, artifact_ids = self.question, self.thread['project'], self.artifact_ids
        in_full = self.documents_read_in_full()
        # Coverage is reported against a list of sources only when the list is short enough to be read.
        listed = artifact_ids if artifact_ids is not None and len(artifact_ids) <= MAX_SELECTED_MATERIAL else None
        coverage_plan = answer_coverage.plan(question, listed)
        if artifact_ids is not None:
            coverage_plan['material_count'] = len(artifact_ids)
        unavailable = self.ws.index.unavailable_derived(project, artifact_ids)
        if unavailable:
            coverage_plan['unavailable_sources'] = [dict(artifact_id=aid, **value) for aid, value in sorted(unavailable.items())]
        coverage_plan['project'] = project
        coverage_plan['hash'] = digest({k: v for k, v in coverage_plan.items() if k != 'hash'})
        words, receipts, warnings = self.search_words()
        result = self.ws.index.search(question, project, limit=FOUND_EXCERPTS, per_document=FOUND_PER_DOCUMENT, words=words,
                                      artifact_ids=artifact_ids, policy_config=(self.job.get('weight_policy') or {}).get('config'),
                                      may_send=self.may_send())
        found = result['results'] or self.citations_of_previous_answer()
        self.search = {k: v for k, v in result.items() if k != 'results'}
        self.search.update(words=words, warnings=warnings + self.search.get('warnings', []),
                           ranking_receipts=receipts + self.search.get('ranking_receipts', []))
        found_ids = {r['id'] for r in found}
        read = [r for r in self.pages_of_documents(in_full, unavailable) if r['id'] not in found_ids]
        if unavailable and not found and not read:
            coverage = answer_coverage.snapshot(self.store, coverage_plan, found, read, [])
            with self.store.tx() as db:
                current = self.store.get('job', self.job_id, db=db)
                if not current:
                    raise ValueError('JOB_NOT_FOUND')
                self.store.put('job', self.job_id, current['project'], dict(current, evidence_coverage=coverage), db=db)
            raise ValueError('EVIDENCE_NO_CURRENT_SOURCE')
        cross_document = bool(CROSS_DOCUMENT.search(question))
        self.intent = self.question_intent()
        if cross_document and len({answer_coverage.document_key(r) for r in found + read}) < 2:
            raise ValueError('TENSION_NEEDS_TWO_PAPERS')
        task_intent = 'agent' if self.job.get('kind') == 'agent' else self.intent
        self.context, self.summary = self.model_context(found, read, words, coverage_plan,
                                                        dict(self.request_context, task_intent=task_intent))
        self.admitted = {e['id'] for e in self.context['evidence']}
        # Pages were read once per document; what is kept is read again, for the details of its own excerpt.
        self.refs = [r if r['id'] in found_ids else dict(self.ws.index.read(r['id'], project), selection=r['selection'])
                     for r in found + read if r['id'] in self.admitted]
        self.coverage_snapshot = answer_coverage.snapshot(self.store, coverage_plan, found, found + read, self.refs)
        self.evidence_context = {'question': question, 'coverage': self.coverage_snapshot, 'retained': self.refs,
                                 'read': [r['id'] for r in found + read]}
        coverage = self.search.get('vector_coverage')
        if not coverage or coverage['with_vector'] < coverage['pieces']:
            self.ws.make_vectors(project)  # for the next question; this one is answered with those there are
        self.checkpoint()
        # The context budget may have dropped one of the papers the question compares.
        if cross_document and len({answer_coverage.document_key(r) for r in self.refs}) < 2:
            raise ValueError('COMPARISON_CONTEXT_TOO_SMALL')

    def documents_read_in_full(self):
        """The documents whose pages are candidates besides what the search found: all of a short list; of a larger
        project, only what the conversation itself names (its attachments and chosen material)."""
        if not self.artifact_ids:
            return []
        if len(self.artifact_ids) <= MAX_SELECTED_MATERIAL:
            return self.artifact_ids
        return self.job.get('named_ids') or []

    def may_send(self):
        """Whether the question may be sent to a service for its search. A conversation with a local model, or without one,
        keeps it on this computer, also when an agent is asked: the agent's own model says nothing of that."""
        if self.job.get('kind') == 'agent':
            ref = self.ws.attachments.profile(self.thread)
            kind = next((o['profile_kind'] for o in self.ws.catalog() if o['profile_ref'] == ref), None)
        else:
            kind = (self.job.get('model_binding') or {}).get('profile_kind')
        return kind in {'API', 'CLI'}

    def search_words(self):
        """(the words a chat model writes for the search, the call's receipts, a warning when it could not)."""
        config = (self.job.get('weight_policy') or {}).get('config') or {}
        # A question handed to an agent is searched with the help of the conversation's own chat model.
        conversation = self.ws.attachments.profile(self.thread) if self.job.get('kind') == 'agent' else self.settings['profile_ref']
        profile = search_words.profile_for(config.get('words_profile_ref', search_words.CONVERSATION), conversation)
        if not profile or not self.ws.model or self.received:
            return [], [], []
        withheld = set((self.job.get('topic_snapshot') or {}).get('withheld_message_ids', []))
        earlier = [m['text'] for m in self.thread['messages'] if m['role'] == 'user' and m['id'] not in withheld][-2:]
        try:
            words, receipts = search_words.write(self.ws, profile_ref=profile, question=self.question, earlier=earlier,
                                                 project=self.thread['project'], artifact_ids=self.artifact_ids, job_id=self.job_id)
        except Exception as exc:  # noqa: BLE001 - the question is then searched by its own words
            self.checkpoint()
            receipt = getattr(exc, 'execution_receipt', None)
            return [], [receipt] if receipt else [], [{'component': 'Words', 'code': str(exc)[:120], 'fallback': 'question'}]
        self.checkpoint()
        return words, [r for r in receipts if r], []

    def question_intent(self):
        if COMPARISON.search(self.question):
            return 'comparison'
        return 'knowledge' if KNOWLEDGE.search(self.question) else 'question'

    def citations_of_previous_answer(self):
        """A short follow-up may omit the topic: reuse the still-current citations of the last answer."""
        found = []
        previous = next((m for m in reversed(self.thread['messages']) if m['role'] == 'assistant' and m.get('citations')), None)
        for citation in (previous or {}).get('citations', [])[:8]:
            if self.artifact_ids is not None and citation['artifact_id'] not in self.artifact_ids:
                continue
            try:
                ref = self.ws.index.read(citation['id'], self.thread['project'], expected_hash=citation['content_hash'])
            except (ValueError, OSError):
                continue
            found.append(dict(ref, selection='previous_turn'))
        return found

    def pages_of_documents(self, artifact_ids, unavailable):
        """The excerpts of these documents, page by page and alternating between documents, so that a document counts
        even when few of its excerpts match the question. The file of each is checked once; an excerpt that is kept
        is read again (gather_evidence)."""
        per_document = []
        with self.store.tx() as db:
            for aid in artifact_ids:
                rows = [] if aid in unavailable else db.execute(
                    "SELECT * FROM chunks WHERE artifact_id=? AND id NOT LIKE 'evf\\_%' ESCAPE '\\' ORDER BY page,line_start,id", (aid,)).fetchall()
                if not rows:
                    continue
                try:
                    first = self.ws.index.read(rows[0]['id'], self.thread['project'], db=db)
                except (OSError, ValueError):  # a file that changed since it was added
                    if self.job.get('named_ids') is None:
                        raise  # it was chosen for this question
                    continue
                pages, opening, rest = set(), [], []
                for row in rows:  # first one excerpt of every page, then the rest of the document
                    (rest if row['page'] in pages else opening).append(row)
                    pages.add(row['page'])
                first.pop('structure_refs', None)  # of this excerpt only
                per_document.append([dict(first, id=row['id'], text=row['text'], chunk_hash=row['hash'], page=row['page'],
                                          line_start=row['line_start'], line_end=row['line_end'],
                                          selection='selected_document_page' if row in opening else 'selected_document_context')
                                     for row in opening + rest])
        return [rows[n] for n in range(max((len(rows) for rows in per_document), default=0)) for rows in per_document if n < len(rows)]

    def model_context(self, found, read, words, coverage_plan, request_context):
        """The context the model sees: memories, conversation history, research topic and excerpts, trimmed to the
        configured character budget. Excerpts may take the most of it, history what they leave but at least a third
        (oldest messages go first, then the notes of older ones, then memories)."""
        from memorive.research.workspace.context_selection import compose, confirmed_table_excerpt_ids
        ws, thread, settings, question = self.ws, self.thread, self.settings, self.question
        memories = [] if thread['temporary'] or not settings['memory_enabled'] else [
            m for m in ws.store.list('memory') if m['active'] and (m['scope'] == 'user' or m['project'] == thread['project'])]
        if '_memory_snapshot' in settings:
            memories = settings['_memory_snapshot']
        selected = None if self.artifact_ids is None else set(self.artifact_ids)
        topic_snapshot = self.job.get('topic_snapshot') or ws.topic.snapshot(thread, self.artifact_ids)
        messages, withheld_history = [], []
        for message in thread['messages']:
            if message['id'] in topic_snapshot.get('withheld_message_ids', []):
                withheld_history.append(message['id'])
                continue
            try:  # history that cites material outside the scope, or changed since, is left out
                for citation in message.get('citations', []):
                    if selected is not None and citation['artifact_id'] not in selected:
                        raise ValueError('HISTORY_OUTSIDE_SCOPE')
                    ws.index.read(citation['id'], thread['project'], expected_hash=citation['content_hash'])
            except (ValueError, OSError):
                withheld_history.append(message['id'])
                continue
            messages.append(message)
        keep = settings['recent_messages']
        older = messages[:-keep] if len(messages) > keep else []
        summary = [{'message_id': m['id'], 'role': m['role'], 'excerpt': m['text'][:300]} for m in older[-16:]]
        payload = {
            '_thread_scope': digest(thread['id']), '_temporary': thread['temporary'],
            'confirmed_memory': [{'id': m['id'], 'revision': m['revision'], 'text': m['text']} for m in memories[:12]],
            'extractive_summary': summary,
            'recent_messages': [{'message_id': m['id'], 'role': m['role'], 'text': m['text']} for m in messages[-keep:]],
            'evidence': [],
            'question': question,
            'withheld_history_ids': withheld_history,
        }
        # The whole request counts against the budget, before the topic is allocated and anything trimmed.
        payload.update(copy.deepcopy(request_context))
        budget = settings['context_chars']
        # How many sources there are, not a list of their ids: of a large project the list alone would fill the budget.
        payload['source_scope'] = {
            'material_count': coverage_plan.get('material_count'), 'facets': [f['label'] for f in coverage_plan['facets']],
            'notice': 'Only the excerpts below were supplied, of the material found for this question; a text with … is part '
                      'of its excerpt. Missing excerpts or Card fields are not absence in the source. Facet sufficiency remains '
                      'unassessed.'}
        if coverage_plan.get('unavailable_sources'):
            payload['source_scope']['unavailable_sources'] = coverage_plan['unavailable_sources']
            payload['source_scope']['notice'] += (' Excluded knowledge has unavailable source versions; its saved review state '
                                                  'is unchanged. Do not treat it as current evidence or infer scientific rejection.')
        table_parts = confirmed_table_excerpt_ids(found + read, question)
        if len(table_parts) > 1:
            # Reserve the digits before packing. Only the count in the actual request is reported.
            payload['source_scope']['minimum_supplied_table_excerpt_count'] = len(found) + len(read)
        # The research topic gets what the rest leaves of the budget, and a small share at most: the material is what answers.
        structural = dict(payload, confirmed_memory=[], extractive_summary=[], recent_messages=[], research_topic={})
        topic_budget = max(0, budget - len(packed(structural)) + 2)
        shown_ids = {r['artifact_id'] for r in found + read}
        payload['research_topic'] = ws.topic.context(topic_snapshot, topic_budget, optional_limit=topic_share(budget),
                                                      artifact_ids=shown_ids, thread_id=thread['id'])

        fixed = len(packed(dict(payload, confirmed_memory=[], extractive_summary=[], recent_messages=[])))
        wanted = sum(len(packed(self.evidence_entry(r, r['text']))) + 1 for r in found + read)
        for_history = budget - min(wanted, (budget - fixed) * 2 // 3)
        while len(packed(payload)) > for_history and payload['recent_messages']:
            payload['recent_messages'].pop(0)
        while len(packed(payload)) > for_history and payload['extractive_summary']:
            payload['extractive_summary'].pop(0)
        while len(packed(payload)) > for_history and payload['confirmed_memory']:
            payload['confirmed_memory'].pop()
        room = budget - len(packed(payload))
        payload['evidence'] = [self.evidence_entry(r, text) for r, text in compose(
            found, read, question, words, room, lambda r, text: len(packed(self.evidence_entry(r, text))) + 1)]
        if len(table_parts) > 1:
            supplied = confirmed_table_excerpt_ids(payload['evidence'], question)
            if supplied:
                payload['source_scope']['minimum_supplied_table_excerpt_count'] = len(supplied)
            else:
                del payload['source_scope']['minimum_supplied_table_excerpt_count']
        shown_ids = {e['artifact_id'] for e in payload['evidence']}
        for change in payload['research_topic']['changes']:
            change['artifact_ids'] = [i for i in change['artifact_ids'] if i in shown_ids]
        if len(packed(payload)) > budget:
            raise ValueError('QUESTION_EXCEEDS_CONTEXT_BUDGET')
        return payload, summary

    @staticmethod
    def evidence_entry(ref, text):
        """An excerpt as the model is shown it. Hashes and the places in the page layout (up to 16, longer than the text
        itself) are left out: they say nothing to it and cost room. The saved answer keeps them."""
        fields = ('id', 'artifact_id', 'document_id', 'title', 'page', 'line_start', 'line_end')
        optional = ('material_layer', 'material', 'knowledge_review', 'line_basis', 'source_warnings')
        return {**{k: ref.get(k) for k in fields}, 'text': text, **{k: ref[k] for k in optional if k in ref}}

    # --- 3. request -------------------------------------------------------------------------------

    def build_request(self):
        from memorive.models.gateway.research_prompt_cache import CHAT_RULES, research_prompt
        from memorive.research.workspace.skill_bridge import METHOD_RULES
        self.response_schema = None
        response_contract = None
        own = READERS_OWN if any(e.get('material') in {'note', 'annotation'} for e in self.context['evidence']) else ''
        rules = CHAT_RULES + own
        evidence_ids = [e['id'] for e in self.context['evidence']]
        # With no excerpt to answer from, the model is asked only what is missing (no_material.py).
        self.no_material = bool(self.settings['profile_ref']) and not evidence_ids and self.job.get('kind') != 'agent'
        if self.settings['profile_ref']:
            from memorive.research.workspace.desktop import ANSWER_SCHEMA
            from memorive.research.workspace.response_contract import REVISION, bind_evidence
            base_schema = ANSWER_SCHEMA
            if self.no_material:
                from memorive.research.workspace import no_material
                base_schema, rules = no_material.SCHEMA, no_material.RULES
            if self.job.get('kind') == 'agent':
                # An agent job answers in the agent's format: its own instructions, then the chat rules
                # (citation marks, language, knowledge draft).
                from memorive.research.opportunities.research_opportunities import instructions, schema
                base_schema = schema()
                rules = instructions() + '\n' + CHAT_RULES + own
            self.response_schema = bind_evidence(base_schema, evidence_ids)
            response_contract = {'revision': REVISION, 'schema_sha256': digest(self.response_schema), 'evidence_ids': evidence_ids}
        with self.store.tx() as db:
            current = self.store.get('job', self.job_id, db=db)
            if not current:
                raise ValueError('JOB_NOT_FOUND')
            self.store.put('job', self.job_id, current['project'], dict(current, evidence_coverage=self.coverage_snapshot,
                           response_contract=response_contract), db=db)
        # A retry's frozen evidence is never trimmed again, for instance after a style change.
        if len(packed(self.context)) > self.settings['context_chars']:
            raise ValueError('RETRY_CONTEXT_EXCEEDS_CONTEXT_BUDGET' if self.job.get('retry_of') else 'QUESTION_EXCEEDS_CONTEXT_BUDGET')
        self.ws.versions.validate_context(self.job, self.context, self.refs)
        self.checkpoint()
        # The reading method asks for an answer with citations; a reply with no material only says what is missing.
        self.prompt = research_prompt(rules if self.no_material else rules + '\n' + METHOD_RULES, self.context)

    # --- 4. model ---------------------------------------------------------------------------------

    def ask_model(self):
        self.value = {}
        self.engine = 'evidence_only'
        self.citations = [r['id'] for r in self.refs[:LISTED_EXCERPTS]]
        self.handoff = bool(HANDOFF.search(self.question))
        if not self.settings['profile_ref']:
            self.text = self.excerpt_list()
            return
        model = self.ws.agent_model if self.job.get('kind') == 'agent' else self.ws.model
        if not model:
            raise ValueError('CHAT_MODEL_RUNNER_UNAVAILABLE')
        if self.job.get('kind') == 'agent':
            self.save_agent_handoff()
        if self.received:
            from memorive.research.workspace.model_receipts import verified_result  # imported here, as in desktop.py: it loads memorive/desktop/settings
            snapshot, kept = self.received
            result = verified_result(kept, snapshot)  # as the model function checks a result it receives
            if self.job.get('sent_request'):
                self.prompt = self.job['sent_request']['prompt']  # what the model was given, as it was given
        else:
            self.keep_sent_request()
            result = model(profile_ref=self.settings['profile_ref'], prompt=self.prompt, job_id=self.job_id,
                           response_schema=self.response_schema)
        self.value = result['response']
        self.usage = result.get('execution_receipt', {})
        self.tries = len(result.get('recovery_attempts') or [])
        self.engine = result.get('model_name', 'configured_model')
        if self.no_material:
            from memorive.research.workspace import no_material
            self.text, self.no_material_record = no_material.answer(
                self.value, self.thread, self.request_context['language_context'], self.question)
            self.citations = []
        else:
            self.check_answer()

    def keep_sent_request(self):
        """Keep on the job what the model is about to be sent: if the app stops before the answer is saved,
        the result received for this call is saved with this evidence and prompt."""
        sent = {'context': self.context, 'summary': self.summary, 'refs': self.refs, 'search': self.search,
                'intent': self.intent, 'coverage_snapshot': self.coverage_snapshot,
                'evidence_context': self.evidence_context, 'prompt': self.prompt}
        with self.store.tx() as db:
            job = self.store.get('job', self.job_id, db=db)
            if self.ws.closed or not job or job['status'] != 'RUNNING' or job.get('cancel_requested'):
                raise ValueError('RESEARCH_CANCELLED')
            self.store.put('job', self.job_id, job['project'], dict(job, sent_request=copy.deepcopy(sent)), db=db)

    def check_answer(self):
        """The answer must have text, and cite only excerpts the model was shown. Where it did not, the model was asked
        again (models/execution/retry.py); this is what it wrote last."""
        from memorive.models.execution.retry import answer_fault
        fault = answer_fault(self.response_schema, self.value)
        if fault:
            raise ValueError(fault[0])
        self.text = self.value['answer']
        self.citations = self.value['citations']
        # Older interrupted jobs sometimes lack the exact sent request.
        if not self.received or self.job.get('sent_request'):
            from memorive.research.workspace.excerpt_counts import reconcile_table_excerpt_count
            self.text, self.excerpt_count_corrections = reconcile_table_excerpt_count(
                self.text, self.context['question'], self.context['evidence'])
            from memorive.research.workspace.passage_citations import complete_page_reference
            self.text, self.citations, self.passage_reference = complete_page_reference(
                self.text, self.citations, self.context['question'], self.context['evidence'])

    def excerpt_list(self):
        language = self.request_context['language_context']
        if not self.refs:
            return choose(language,
                          '当前项目中没有找到足够相关的证据。请检查资料范围、刷新索引，或准备材料交给 Agent。',
                          'No sufficiently relevant evidence was found in this project. Check the material scope, '
                          'refresh the index, or prepare materials for an agent.',
                          'このプロジェクトでは十分に関連する証拠が見つかりませんでした。資料の範囲を確認し、索引を更新するか、'
                          'エージェントに渡す資料を用意してください。')
        heading = choose(language,
                         '已找到以下资料片段。当前为本地检索模式，可在输入框选择模型继续提问。\n\n',
                         'The excerpts below were retrieved locally. Select a model in the input area to continue.\n\n',
                         '以下の断片をローカル検索で取得しました。入力欄でモデルを選択して質問を続けられます。\n\n')
        return heading + '\n\n'.join(f'[{i + 1}] {r["title"]}\n{r["text"][:550]}' for i, r in enumerate(self.refs[:LISTED_EXCERPTS]))

    def save_agent_handoff(self):
        """An agent job: save the hand-off pack the agent works from (its prompt is made in build_request)."""
        from memorive.research.opportunities.research_opportunities import instructions
        context, thread = self.context, self.thread
        pack = {
            'schema_version': 'MemoAgentHandoff-v2', 'project': thread['project'], 'thread_id': thread['id'],
            'question': self.question, 'agent': self.settings['agent'], 'evidence': self.refs,
            'conversation_summary': [{'role': m['role'], 'text': m.get('text', m.get('excerpt', ''))}
                                     for m in context['extractive_summary'] + context['recent_messages']],
            'instructions': instructions(), 'language_context': copy.deepcopy(self.request_context['language_context']),
            'expression_preference': self.job['answer_style'],
            'expression_scope': 'User preference only; does not replace receiving agent permissions or task instructions',
            'created_at': now(), 'external_transmission': True, 'artifact_ids': self.artifact_ids,
            'profile_ref': self.settings['profile_ref'],
        }
        pack['content_hash'] = digest(pack)
        with self.store.tx() as db:
            job = self.store.get('job', self.job_id, db=db)
            if not job or job['status'] != 'RUNNING' or job.get('cancel_requested'):
                raise ValueError('RESEARCH_CANCELLED')
            self.store.put('handoff', 'handoff_' + self.job_id, thread['project'], pack, db=db)
            self.store.put('job', self.job_id, job['project'],
                           dict(job, handoff_id='handoff_' + self.job_id, progress='AGENT_RUNNING'), db=db)

    # --- 5. save ----------------------------------------------------------------------------------

    def save_answer(self):
        """Save the answer, unless the job ended or the workspace closed while the model was running."""
        job, thread = self.job, self.thread
        with self.store.tx() as db:
            latest = self.store.get('job', self.job_id, db=db)
            if not latest:
                return
            if self.ws.closed and latest['status'] in LIVE:
                self.store.put('job', self.job_id, job['project'], dict(latest, status='INTERRUPTED', usage=self.usage,
                               error='Workspace closed; result discarded', elapsed_ms=self.elapsed_ms()), db=db)
                return
            if latest['status'] not in LIVE:  # cancelled, or marked interrupted by a restart, meanwhile
                if self.usage:
                    self.store.put('job', self.job_id, job['project'], dict(latest, late_usage=self.usage,
                                   late_result='DISCARDED', elapsed_ms=self.elapsed_ms()), db=db)
                return
            if latest['cancel_requested']:
                self.store.put('job', self.job_id, job['project'],
                               dict(latest, status='CANCELLED', usage=self.usage, elapsed_ms=self.elapsed_ms()), db=db)
                return
            current = self.store.get('thread', thread['id'], db=db)
            if not current:
                return
            if current.get('archived'):
                raise ValueError('THREAD_ARCHIVED')
            # The inputs frozen with the question (model, memories, what the answer rests on of the excerpts) must still hold.
            # One that it does not name may have changed: a note of the project that is being written on.
            named = packed([self.value, self.citations])
            self.ws.versions.validate_context(job, self.context, [r for r in self.refs if r['id'] in named], db=db)
            user = copy.deepcopy(job['question_message'])
            answer = self.answer_message()
            latest.pop('sent_request', None)  # it served a restart before the answer was saved
            if job.get('kind') == 'agent':
                answer['opportunities'] = self.checked_opportunities(answer, db)
                answer['agent_result'] = True
                answer['needs_agent'] = False
            self.propose_knowledge(answer, db)
            user['artifact_ids'] = answer['artifact_ids']
            topic_result = self.ws.topic.commit_answer(job['topic_snapshot'], self.ws.versions.generation_thread(job, db=db), user,
                                                       answer, self.value.get('research_notes', []), self.artifact_ids, db)
            answer['research_progress'] = topic_result
            answer['context']['research_topic'] = self.context['research_topic']
            answer['context']['history_message_ids'] = [m['message_id'] for m in self.context['extractive_summary'] + self.context['recent_messages']]
            answer['context']['withheld_history_ids'] = self.context['withheld_history_ids']
            answer_versions.append(current, user, answer, selection_revision=job['selection_revision'])
            current['summary'] = []
            current['summary_ids'] = []
            if len(current['messages']) == 2 and not current.get('title_custom'):
                current['title'] = self.question[:70]
            current['updated_at'] = now()
            self.store.put('thread', thread['id'], thread['project'], current, db=db)
            self.store.put('job', self.job_id, job['project'], dict(latest, status='COMPLETE', answer_id=answer['id'],
                           elapsed_ms=answer['elapsed_ms'], usage=self.usage), db=db)
            from memorive.research.workspace.search_preferences import interests_on
            if interests_on(self.store, thread['project'], self.settings['use_recent_interests'], db) and not thread['temporary'] and not job.get('retry_of'):
                from memorive.research.ranking.research_interests import term_hashes
                self.store.event('EXPLICIT_RESEARCH_INTEREST', thread['id'], {
                    'query_hash': digest(self.question), 'term_hashes': term_hashes(self.question),
                    'evidence_ids': self.citations, 'project': thread['project']}, db)

    def answer_message(self):
        job, search, context = self.job, self.search, self.context
        by_evidence_id = {r['id']: r for r in self.refs}
        language = copy.deepcopy(self.request_context['language_context'])
        answer = {
            'id': uid('msg_'), 'role': 'assistant', 'text': self.text, 'created_at': now(),
            'citations': [by_evidence_id[i] for i in self.citations],
            'answer_version': 1, 'language_context': language, 'evidence_context': self.evidence_context,
            'claim_reviews': [], 'review_binding': None, 'engine': self.engine, 'usage': self.usage,
            'ranking_policy_hash': search.get('policy_hash'), 'ranking_receipts': search.get('ranking_receipts', []),
            'ranking_warnings': search.get('warnings', []), 'search_words': search.get('words', []),
            'vector_coverage': search.get('vector_coverage'), 'intent': self.intent,
            # Of a whole project the material is what its answer found; the message names only what was chosen for it.
            'artifact_ids': (self.artifact_ids if job.get('named_ids') is None else job['named_ids']) or [],
            'elapsed_ms': self.elapsed_ms(), 'needs_agent': self.handoff,
            'context': {'memory_ids': [m['id'] for m in context['confirmed_memory']],
                        'summary_message_ids': [m['message_id'] for m in context['extractive_summary']],
                        'chars': len(packed(context)), 'estimated_input_tokens': (len(self.prompt) + 2) // 3,
                        'token_estimate_only': True},
        }
        # Everything needed to answer again with the same inputs (AnswerVersions.retry).
        answer['generation'] = {
            'schema_version': 'MemoAnswerGeneration-v1', 'job_id': self.job_id, 'request_id': job['request_id'],
            'topic_snapshot': copy.deepcopy((job.get('retry_snapshot') or {}).get('topic_snapshot') or job['topic_snapshot']),
            'language_context': copy.deepcopy(self.request_context['language_context']),
            'topic_commit_binding': job['topic_snapshot']['binding'], 'style': copy.deepcopy(job['answer_style']),
            'model_binding': copy.deepcopy(job.get('model_binding')), 'model_settings': copy.deepcopy(job['model_settings']),
            'weight_policy': copy.deepcopy(job['weight_policy']), 'artifact_ids': self.artifact_ids, 'named_ids': job.get('named_ids'),
            'context': copy.deepcopy(context), 'summary': self.summary, 'search': search,
            'intent': self.intent,  # its excerpts and coverage are those of the answer's evidence_context (AnswerVersions.retry)
            'prompt_sha256': digest(self.prompt.encode()),
            'actual_instruction_sha256': digest(self.prompt.split('<SOURCE_CONTEXT>', 1)[0].encode()),
            'parent_path_hash': job['parent_path_hash'], 'retry_of': job.get('retry_of'),
        }
        if self.excerpt_count_corrections:
            answer['excerpt_count_corrections'] = self.excerpt_count_corrections
        if self.passage_reference:
            answer['continued_passage_reference'] = self.passage_reference
        if self.no_material_record:
            answer['no_material'] = self.no_material_record
        if self.tries > 1:
            answer['model_tries'] = self.tries
        if self.received and not job.get('sent_request'):
            # Received before a restart by a version that did not keep what it sent: the evidence and prompt
            # recorded here were gathered again and may differ from what the model was given.
            answer['generation']['request_gathered_again_after_restart'] = True
        return answer

    def checked_opportunities(self, answer, db):
        """The agent's research opportunities that pass their check. One that fails (an excerpt the agent
        was not given, a missing field) is left out and noted on the answer; the answer itself is kept, as
        with a knowledge draft, so the user does not have to run the agent again."""
        from memorive.research.opportunities.research_opportunities import MAX_OPPORTUNITIES, validate
        items = self.value.get('opportunities', [])
        if not isinstance(items, list):
            items = [items]
        kept, issues = [], ['OPPORTUNITY_RESULT_INVALID'] * max(0, len(items) - MAX_OPPORTUNITIES)
        items = items[:MAX_OPPORTUNITIES]
        for row in items:
            try:
                kept += validate([row], self.admitted)
            except ValueError as exc:
                issues.append(str(exc))
        if issues:
            answer['opportunity_issues'] = issues
            self.store.event('OPPORTUNITY_WITHHELD', self.job_id, {'reasons': issues, 'answer_preserved': True}, db)
        return kept

    def propose_knowledge(self, answer, db):
        """A comparison, knowledge or agent answer may carry a knowledge draft: propose it for review,
        or note on the answer why it was withheld."""
        draft = self.value.get('knowledge_draft')
        if draft is None or (self.intent not in {'comparison', 'knowledge'} and self.job.get('kind') != 'agent'):
            return
        issue = None
        if not isinstance(draft, dict) or set(draft) != {'title', 'claim', 'scope', 'limitations', 'evidence_ids'}:
            issue = 'KNOWLEDGE_DRAFT_INVALID'
        elif any(not isinstance(draft[k], str) or not draft[k].strip() for k in ('title', 'claim', 'scope', 'limitations')):
            issue = 'KNOWLEDGE_DRAFT_INVALID'
        elif (not isinstance(draft['evidence_ids'], list) or not draft['evidence_ids']
              or any(not isinstance(i, str) or i not in self.admitted for i in draft['evidence_ids'])):
            issue = 'KNOWLEDGE_DRAFT_CITATION_INVALID'
        if issue:
            answer['knowledge_draft_issue'] = issue
            self.store.event('KNOWLEDGE_DRAFT_WITHHELD', self.job_id, {'reason': issue, 'draft_hash': digest(draft), 'answer_preserved': True}, db)
            return
        proposal = self.ws.feedback.propose(project=self.thread['project'], **draft, origin='desktop',
                                            language_context=self.request_context['language_context'], db=db)
        answer['feedback_id'] = proposal['id']
        self.store.put('answer_feedback', answer['id'], self.thread['project'],
                       dict(thread_id=self.thread['id'], answer_id=answer['id'], feedback_id=proposal['id'], job_id=self.job_id), db=db)

    # --- failure ----------------------------------------------------------------------------------

    def record_failure(self, exc):
        """End the job with the error. A late error never undoes a saved answer or a restart's decision."""
        usage = getattr(exc, 'execution_receipt', None) or self.usage
        with self.store.tx() as db:
            job = self.store.get('job', self.job_id, db=db)
            if job and job['status'] in {'QUEUED', 'RUNNING', 'CANCELLED'}:
                self.store.put('job', self.job_id, job['project'], dict(
                    job, status='CANCELLED' if job.get('cancel_requested') else 'ERROR', error=str(exc)[:180], usage=usage,
                    ranking_receipts=self.search.get('ranking_receipts', []), elapsed_ms=self.elapsed_ms()), db=db)
