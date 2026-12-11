"""Restricted MCP view over the stable API; reuses the adopted MCP framing.

Once the host has finished the handshake, and at its calls (at most every RECHECK seconds), the access's receipt is
written (client_receipts.py): what the host finds with the access as it is set then, for the settings page.
"""
import json,sys,time
from memorive.research.workspace import client_receipts
from memorive.research.workspace.agent_protocol import Protocol,DESCRIPTIONS as RESEARCH
from memorive.research.workspace.developer_api import VERSION,SCHEMAS,METHOD_SCOPE,WHERE_GRANTED
from memorive.research.workspace.judgment_history import ABOUT as JUDGMENTS
from memorive.research.workspace.work_memory import DESCRIPTIONS as WORK,INSTRUCTIONS,READ_ONLY
from memorive.research.workspace.card_drafts import DESCRIPTIONS as CARD_DRAFTS,READ_ONLY as CARD_DRAFTS_READ_ONLY

# What an agent is told of a tool: the research tools' own words, and these for what this interface adds or does otherwise.
DESCRIPTIONS={**RESEARCH,**WORK,**CARD_DRAFTS,'memo.judgment_history':JUDGMENTS,
    'memo.capabilities':'Start here for questions about a Memorive project or its papers. Pass view=start for visible projects and a short operating guide. Omit view for the full catalog.',
    'memo.paper_search':"Papers of one project that fit a query, one row per paper: the card version the project holds, the layers and card fields the words were found in, a short excerpt or two, and the calls to make next. Each excerpt has its own open call. Open the passages you cite before answering. Words only; no model is asked. paper_limit and excerpts_per_paper given hold for this call only; left out, they are the project's search preferences.",
    'memo.search_preferences':"A project's paper-search preferences: papers per search, excerpts per paper, the ranking preset and whether recent questions weigh, each with where it comes from (the project, or what it inherits), the presets, the recent interests and the last changes. Start here to propose a change.",
    'memo.search_preferences_preview':'The values before and after a change of the search preferences and, with a query, the papers a paper search finds each way, by words only, and the basis to apply it with. Nothing is saved.',
    'memo.search_preferences_apply':"Saves a previewed change of a project's search preferences, only the fields named; a field changed since its preview is not saved (PREVIEW_STALE: preview again). Needs the 'preferences' permission. For this search only, give paper_limit and excerpts_per_paper to memo.paper_search instead.",
    'memo.search_preferences_undo':"Sets the fields of an earlier change back to what they were, a value or inheriting. A field changed again since is left as it is and the answer shows both (CONFLICT). Needs the 'preferences' permission.",
    'memo.card_entries':"The entries of a paper's card in the version the project holds, each with a one-line summary and its credibility, a page at a time.",
    'memo.read_card_entry':'One entry of a card version as the card wrote it, with its qualifiers, its state and the anchors it names in the paper.',
    'memo.paper_notes':"The user's own Zotero highlights, comments and reading notes, by paper: those of one paper, those that fit a query, or one by its note_ref with its state now. Only of the Zotero libraries the user lets this client read; access says which.",
    'memo.read_entry_evidence':"Where one anchor of an entry stands in the paper's text this project holds: the excerpt, code-point ranges and how far the place is known. With only the card in the project, the card's own quote, and the paper is not read.",
    'memo.check_sentence':"One sentence checked against the paper's text this project holds, in the excerpts it cites first (evidence_ids) and then in their paper's own text or paper_id's: for each value it states, a status (matches, mismatch, located, candidates, derived, not_found, not_read), each place with its excerpt, ranges, table caption, row and column and what the sentence names otherwise (mismatch: table, row, column, unit; other_tables: the caption that has the sentence's condition), the cells at the rows and columns the sentence names, and a value worked out as the difference of two cells with both of them. Words are compared, not meaning: read the places before you conclude. history: the knowledge entries that cite what was read; their reasons come from memo_judgment_history.",
    'memo.projects':'The projects this client may use, with the ids the other tools take.',
    'memo.connections':'The folders, Obsidian vaults and Zotero libraries of a project that this client may use.',
    'memo.search':'Excerpts of one project that fit a query best, with their title, page or lines, and links. To cite a result, call memo_read_evidence with its id, project and content_hash as expected_hash. A model is asked only if this client may.',
    'memo.import_preview':'Look through files or bibliography of a connection before they are added; adds nothing.',
    'memo.import_commit':'Add what a preview showed.',
    'memo.outputs':'What Memorive made of a paper: the results to keep in a note.',
    'memo.export':'Write what Memorive made of a paper as a new Markdown file.',
    'memo.writeback_prepare':'Make the text of a note with what Memorive made of a paper; writes nothing.',
    'memo.writeback_ack':'Say that the prepared text is in the note.',
    'memo.job_submit':'Queue a question, an agent task or the processing of a PDF for the desktop program.',
    'memo.job_lookup':'What became of a memo.job_submit whose answer was lost: accepted with its job, refused with why, or unknown. Read it before sending again.',
    'memo.job_cancel':'Cancel a job this client submitted.',
    'memo.events':'What happened in the projects of this client since a cursor.'}
OFF=f'This access is switched off in Memorive, or was deleted there. The user can switch it on, or make a new one and give you its configuration, in {WHERE_GRANTED}.'
RECHECK=30

class ScopedProtocol(Protocol):
    def __init__(self,workspace,client_id):
        super().__init__(workspace)
        self.client_id=client_id
        # The host as its initialize named it, and when the access was last checked (time.monotonic).
        self.host,self.checked={},None
    def receipt(self):
        client_receipts.record(self.workspace.developer,self.client_id,self.host)
        self.checked=time.monotonic()
    def handle(self,request):
        if not isinstance(request,dict) or request.get('jsonrpc')!='2.0':
            return super().handle(request)
        identity=request.get('id')
        method=request.get('method')
        if method not in {'tools/list','tools/call'} or identity is None:
            out=super().handle(request)
            if method=='initialize' and out and 'result' in out:
                out['result']['serverInfo']['version']=VERSION
                info=(request.get('params') or {}).get('clientInfo')
                info=info if isinstance(info,dict) else {}
                self.host={k:info[k][:100] for k in ('name','version') if isinstance(info.get(k),str)}
                client=self.workspace.store.get('developer_client',self.client_id)
                if client and client['enabled'] and 'work' in client['scopes']:
                    out['result']['instructions']+=' '+INSTRUCTIONS
            elif method=='notifications/initialized':
                self.receipt()
            return out
        try:
            if not self.initialized:
                raise ValueError('INITIALIZE_FIRST')
            api=self.workspace.developer
            if method=='tools/list':
                try:
                    able=api.call(self.client_id,'memo.capabilities')
                except ValueError as e:
                    if str(e)!='CLIENT_DISABLED_OR_UNKNOWN':
                        raise
                    able=None  # one tool is left, so that the agent can say why there are no others
                open_world={'memo.job_submit','memo.search'} if able and 'model' in able['scopes'] else {'memo.job_submit'}
                result={'tools':[{'name':m.replace('.','_'),'description':DESCRIPTIONS[m] if able else OFF,'inputSchema':s,
                    'annotations':{'readOnlyHint':METHOD_SCOPE[m] in {'read','events'} or m in READ_ONLY|CARD_DRAFTS_READ_ONLY,'destructiveHint':m=='memo.job_cancel','openWorldHint':m in open_world}}
                    for m,s in (able['methods'] if able else {'memo.capabilities':SCHEMAS['memo.capabilities']}).items()]}
            else:
                params=request.get('params') or {}
                mapping={m.replace('.','_'):m for m in SCHEMAS}
                try:
                    name=mapping.get(params.get('name'))
                    if name is None:
                        raise ValueError('API_METHOD_NOT_FOUND')
                    value=api.call(self.client_id,name,params.get('arguments') or {})
                    result={'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False)}],'isError':False}
                except (ValueError,KeyError,TypeError,OSError) as e:
                    said=str(e)[:180]
                    result={'content':[{'type':'text','text':said+': '+OFF if said=='CLIENT_DISABLED_OR_UNKNOWN' else said}],'isError':True}
                # Papers added since the host loaded Memorive, the access switched off and on again or given other
                # scopes or projects while the host has it open.
                if self.checked is not None and time.monotonic()-self.checked>=RECHECK:
                    self.receipt()
            return {'jsonrpc':'2.0','id':identity,'result':result}
        except (ValueError,TypeError,KeyError) as e:
            return {'jsonrpc':'2.0','id':identity,'error':{'code':-32602,'message':str(e)[:180]}}

def serve(ws,client_id,stdin=None,stdout=None):
    inp=stdin or sys.stdin
    out=stdout or sys.stdout
    p=ScopedProtocol(ws,client_id)
    while True:
        line=inp.readline(4*1024*1024+1)
        if not line:
            break
        if len(line)>4*1024*1024:
            raise ValueError('MCP_MESSAGE_TOO_LARGE')
        try:
            r=p.handle(json.loads(line))
        except json.JSONDecodeError:
            r={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        if r is not None:
            out.write(json.dumps(r,ensure_ascii=False)+'\n')
            out.flush()
