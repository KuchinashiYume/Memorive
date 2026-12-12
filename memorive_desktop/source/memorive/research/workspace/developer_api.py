"""Versioned local developer surface. Client grants are policy, not an OS sandbox.

Only the trusted desktop edits grants. Existing local integrations remain
compatible; --client selects the restricted surface. No HTTP listener or keys.
"""
import json,re,sys,time
from pathlib import Path
from memorive.platform.program_entry import program_command,workspace_arguments
from memorive.research.workspace.evidence_links import desktop_link
from memorive.research.workspace.agent_forms import forms
from memorive.research.workspace.skill_install import AGENTS as KNOWN_AGENTS,APPS
from memorive.research.workspace.store import uid,digest,now,packed
from memorive.research.workspace.agent_protocol import SCHEMAS as RESEARCH_SCHEMAS,validate_arguments
from memorive.research.workspace.paper_reading import METHODS as PAPER_METHODS,evidence_call
from memorive.research.ranking.research_policy import PRESETS
from memorive.models import answer_styles
from memorive.research.workspace.search_preferences import SearchPreferences,METHODS as PREFERENCE_METHODS
from memorive.research.workspace import judgment_history,private_notes,task_progress
from memorive.research.workspace.card_drafts import METHODS as CARD_DRAFT_METHODS,SCHEMAS as CARD_DRAFT_SCHEMAS
from memorive.research.workspace.client_receipts import KIND as RECEIPTS
from memorive.research.workspace.work_memory import SCHEMAS as WORK_SCHEMAS,WorkMemory

# 1.1.0 added reading papers by their cards (paper_reading.py) and what capabilities says of the guide and of what
# the client sees; the methods of 1.0.0 answer as before. 1.2.0 added the reader's own Zotero highlights, comments and
# notes by paper (memo.paper_notes), granted apart (private_notes.py): since then no method gives them without the grant.
# 1.3.0 added handing back a card (card_drafts.py). 1.4.0 added why knowledge entries say what they say
# (memo.judgment_history) and the reason of a draft (memo.submit_draft). 1.5.0 added a project's search preferences
# (search_preferences.py): read and previewed with 'read', changed and undone with 'preferences', which no client had
# before; a paper search without paper_limit or excerpts_per_paper goes by them. 1.6.0 added finding a job whose answer
# was lost (memo.job_lookup) and where a job stands (task_progress.py). 1.7.0 added checking one sentence against the
# paper's text (memo.check_sentence, sentence_check.py), with the knowledge entries that cite what it read, and the
# user's answer style to what capabilities says (answer_style), which no method changes.
# 1.8.0 adds the compact project and guide view of memo.capabilities.
# 1.9.0 adds a version-bound open call to each paper-search excerpt and each exact evidence read.
VERSION='1.9.0'
# The guide an Agent reads first, shipped in integrations/developer beside api-v1.schema.json.
GUIDE='MEMORIVE_AGENT.md'
# Where the user gives an access, as the English page names it (中文：设置 › Agent 接入；日本語：設定 › Agent 接続).
WHERE_GRANTED="Memorive: Settings, Agent Access"
SCOPES=('read','events','import','draft','export','writeback','automation','model','work','preferences')
DESKTOP=frozenset({'memo.developer_state','memo.developer_save','memo.developer_delete','memo.automation_save','memo.developer_config'})
# What is saved of a client; 'agent' (the id of one of skill_install.AGENTS or APPS, or '') may be left out. So may
# 'private_notes', the grants of the reader's own Zotero notes (private_notes.py), which no field list here names: a
# client saved without it keeps the grants it had, of the projects it still has (private_notes.checked).
AGENTS=tuple(a['id'] for a in (*KNOWN_AGENTS,*APPS))
CLIENT_FIELDS=('name','enabled','agent','projects','connection_ids','scopes')
ALL_PROJECTS=['*']  # a client's projects: every project, also those made later
# The choices of the settings page's normal mode.
CARD_ACCESS=['read','events','import','automation','model']
ALL_CONNECTIONS=['*']  # all sources within the client's granted projects, including new sources
ACCESS_PRESETS=({'id':'cards','scopes':CARD_ACCESS},{'id':'read','scopes':['read','events']},{'id':'continue','scopes':['read','events','work']},{'id':'draft','scopes':['read','events','draft']})
AUTOMATION_DEFAULT={'enabled':True,'max_queued':20}
TEXT={'type':'string','minLength':1,'maxLength':16000}
IDS={'type':'array','items':TEXT,'maxItems':2000}
def spec(properties,required=()):
    return {'type':'object','properties':properties,'required':list(required),'additionalProperties':False}
# The card and chunks a question is asked of (memo.job_submit kind analysis_for_card), as memo.outputs gives them in
# the document's processing (card_analysis_refs).
CARD_REF=spec({'source_sha256':TEXT,'job_id':TEXT,'artifact_id':TEXT,'sha256':TEXT},['source_sha256','job_id','artifact_id','sha256'])
SOURCE_REF=spec({'job_id':TEXT,'source_sha256':TEXT,'chunks_ref':spec({'artifact_id':TEXT,'sha256':TEXT},['artifact_id','sha256'])},
    ['job_id','source_sha256','chunks_ref'])
ENTRY_REF={'project':TEXT,'paper_id':TEXT,'card_version_id':TEXT,'entry_id':TEXT}
PREFERENCE_CHANGES={'type':'object','minProperties':1,'additionalProperties':False,
    'description':'The fields to change, each to a value or to null (inherit again).','properties':{
    'paper_limit':{'type':['integer','null'],'minimum':1,'maximum':24},
    'excerpts_per_paper':{'type':['integer','null'],'minimum':1,'maximum':5},
    'preset':{'enum':[*(p['id'] for p in PRESETS),None]},
    'use_recent_interests':{'type':['boolean','null']}}}
SCHEMAS={
    'memo.capabilities':spec({'view':{'type':'string','enum':['start'],'description':'Start in a project with a short guide. Omit for the complete capability catalog.'}}),
    'memo.projects':spec({}),
    'memo.connections':spec({'project':TEXT},['project']),
    **{k:v for k,v in RESEARCH_SCHEMAS.items() if k in {'memo.search','memo.read_evidence','memo.prepare_tension','memo.submit_draft','memo.skill_context','memo.skill_answer'}},
    'memo.import_preview':spec({'connection_id':TEXT,'paths':IDS,'items':{'type':'array','items':{'type':'object'},'maxItems':2000},'bibliography':TEXT}),
    'memo.import_commit':spec({'connection_id':TEXT,'preview_id':TEXT,'preview_hash':TEXT,'selected_ids':IDS},['connection_id','preview_id','preview_hash']),
    'memo.outputs':spec({'connection_id':TEXT,'source_id':TEXT},['connection_id','source_id']),
    'memo.export':spec({'connection_id':TEXT,'source_id':TEXT,'output_ids':IDS},['connection_id','source_id']),
    'memo.writeback_prepare':spec({'connection_id':TEXT,'source_id':TEXT,'external_note_id':TEXT,'existing_text':{'type':'string','maxLength':2097152},'output_ids':IDS,'format':{'enum':['markdown','html']}},['connection_id','source_id','external_note_id']),
    'memo.writeback_ack':spec({'connection_id':TEXT,'plan_id':TEXT,'text_hash':TEXT,'host_text':{'type':'string','maxLength':2097152},'host_note_id':TEXT},['connection_id','plan_id','text_hash']),
    'memo.job_submit':spec({'connection_id':TEXT,'kind':{'enum':['ask','agent','process','process_retry','analysis_for_card']},'source_id':TEXT,'question':TEXT,'thread_id':TEXT,'request_id':TEXT,
        'card_ref':CARD_REF,'source_ref':SOURCE_REF},['connection_id','kind','request_id']),
    'memo.job_status':spec({'job_id':TEXT},['job_id']),
    'memo.job_lookup':spec({'request_id':{**TEXT,'description':'The request_id a memo.job_submit was sent with, whose answer was lost.'}},['request_id']),
    'memo.job_cancel':spec({'job_id':TEXT},['job_id']),
    'memo.events':spec({'cursor':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':200}},[]),
    **WORK_SCHEMAS,
    'memo.judgment_history':judgment_history.SCHEMA,
    'memo.paper_search':spec({'project':TEXT,'query':{'type':'string','minLength':1,'maxLength':8000},
        'artifact_ids':{'type':'array','items':TEXT,'maxItems':24},
        'paper_limit':{'type':'integer','minimum':1,'maximum':24,'description':"Papers to return, for this call only (left out: the project's search preferences)."},
        'excerpts_per_paper':{'type':'integer','minimum':1,'maximum':5,'description':"Excerpts of each paper, for this call only (left out: the project's search preferences)."}},
        ['project','query']),
    'memo.card_entries':spec({'project':TEXT,'paper_id':TEXT,'card_version_id':TEXT,
        'cursor':{**TEXT,'description':'next_cursor of the page before; it keeps the version of the first page.'},
        'limit':{'type':'integer','minimum':1,'maximum':100}},['project','paper_id']),
    'memo.read_card_entry':spec(ENTRY_REF,list(ENTRY_REF)),
    'memo.read_entry_evidence':spec({**ENTRY_REF,'anchor_id':TEXT},[*ENTRY_REF,'anchor_id']),
    'memo.check_sentence':spec({'project':TEXT,'sentence':{'type':'string','minLength':1,'maxLength':4000},
        'evidence_ids':{'type':'array','items':TEXT,'maxItems':24,'description':'The excerpts the sentence cites; they are read first.'},
        'paper_id':{**TEXT,'description':"A paper of the project to read the sentence's values in, beside the papers of the excerpts."}},
        ['project','sentence']),
    'memo.search_preferences':spec({'project':TEXT},['project']),
    'memo.search_preferences_preview':spec({'project':TEXT,'changes':PREFERENCE_CHANGES,
        'query':{'type':'string','minLength':1,'maxLength':8000,'description':'Also give the papers a paper search finds before and after.'},
        'artifact_ids':{'type':'array','items':TEXT,'maxItems':24}},['project','changes']),
    'memo.search_preferences_apply':spec({'project':TEXT,'changes':PREFERENCE_CHANGES,
        'basis':{'type':'object','additionalProperties':TEXT,'description':'basis of the preview of these changes.'}},['project','changes','basis']),
    'memo.search_preferences_undo':spec({'project':TEXT,'change_id':TEXT},['project','change_id']),
    'memo.paper_notes':spec({'project':TEXT,'paper_id':TEXT,'query':{'type':'string','minLength':1,'maxLength':8000},
        'note_ref':{**TEXT,'description':'One note, by the note_ref a list gave, with its state now.'},
        'seen_sha256':{**TEXT,'description':'With note_ref: the sha256 the note had when you read it; its state is edited if its words changed.'},
        'cursor':{**TEXT,'description':'next_cursor of the page before.'},'limit':{'type':'integer','minimum':1,'maximum':100}},['project']),
    **CARD_DRAFT_SCHEMAS,
}
SCHEMAS['memo.import_preview']['required']=['connection_id']
METHOD_SCOPE={m:'read' for m in SCHEMAS}
METHOD_SCOPE.update({'memo.events':'events','memo.import_preview':'import','memo.import_commit':'import',
    'memo.skill_answer':'draft',
    'memo.submit_draft':'draft',**{m:'draft' for m in CARD_DRAFT_METHODS},'memo.export':'export','memo.writeback_prepare':'writeback',
    'memo.writeback_ack':'writeback','memo.job_submit':'automation','memo.job_cancel':'automation',**{m:'work' for m in WORK_SCHEMAS},
    'memo.search_preferences_apply':'preferences','memo.search_preferences_undo':'preferences'})

def developer_folder():
    """integrations/developer of the program: beside Memorive.exe once installed, in memorive_desktop when run from source."""
    return (Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[4])/'integrations/developer'

def validate(method,p):
    if method not in SCHEMAS:
        raise ValueError('API_METHOD_NOT_FOUND')
    # jsonschema is already part of the source/runtime dependencies.
    import jsonschema
    try:
        jsonschema.validate(p,SCHEMAS[method])
    except jsonschema.ValidationError:
        raise ValueError('API_ARGUMENTS_INVALID') from None
    return p

class DeveloperAPI:
    def __init__(self,ws):self.ws=ws;self.store=ws.store;self.work=WorkMemory(ws)
    def automation(self):
        return self.store.get('developer_settings','automation') or dict(AUTOMATION_DEFAULT,id='automation',revision=0)
    def save_automation(self,config,expected_revision,db=None):
        if not isinstance(config,dict) or set(config)!=set(AUTOMATION_DEFAULT) or type(config['enabled']) is not bool or type(config['max_queued']) is not int or not 1<=config['max_queued']<=100:
            raise ValueError('AUTOMATION_SETTINGS_INVALID')
        return self.store.put('developer_settings','automation','',config,expected=expected_revision,db=db)
    def state(self):
        return {'api_version':VERSION,'transport':'stdio','clients':self.store.list('developer_client'),
            'projects':[{'id':p['id'],'name':p['name']} for p in self.store.list('project')],
            'connections':[{'id':c['id'],'name':c['name'],'project':c['project'],'root':c['root'],'enabled':c['enabled'],'provider':c['provider'],
                **({'private_notes':self.synced_notes(c)} if c['provider']=='zotero' else {})} for c in self.store.list('connection')],
            'scopes':list(SCOPES),'automation':self.automation(),'jobs':[self.job_projection(j) for j in self.store.list('connector_action') if j.get('client_id')][:40]}
    def save(self,config,client_id=None,expected_revision=0,db=None):
        if not isinstance(config,dict) or set(config)-{'private_notes'}|{'agent'}!=set(CLIENT_FIELDS) or config.get('agent','') not in ('',*AGENTS):
            raise ValueError('CLIENT_SETTINGS_INVALID')
        if not isinstance(config['name'],str) or not config['name'].strip() or len(config['name'])>100 or type(config['enabled']) is not bool:
            raise ValueError('CLIENT_SETTINGS_INVALID')
        for k in ('projects','connection_ids','scopes'):
            if not isinstance(config[k],list) or len(config[k])>100 or any(not isinstance(i,str) for i in config[k]):
                raise ValueError('CLIENT_SETTINGS_INVALID')
        if not config['projects'] or set(config['scopes'])-set(SCOPES):
            raise ValueError('CLIENT_SCOPE_INVALID')
        for project in [] if config['projects']==ALL_PROJECTS else config['projects']:
            if not self.store.get('project',project):
                raise ValueError('PROJECT_NOT_FOUND')
        granted=self.projects_of(config)
        for identity in [] if config['connection_ids']==ALL_CONNECTIONS else config['connection_ids']:
            c=self.ws.connections.connection(identity,False)
            if c['project'] not in granted:
                raise ValueError('CLIENT_CONNECTION_SCOPE_INVALID')
        identity=client_id or uid('client_')
        old=self.store.get('developer_client',client_id) if client_id else {}
        if old is None:
            raise ValueError('CLIENT_NOT_FOUND')
        had=old.get('private_notes',[])
        notes=private_notes.checked(self.ws,config.get('private_notes',had),granted,had)
        # When it was last switched on: a host's receipt counts from then (client_receipts.py).
        since=now() if config['enabled'] and not old.get('enabled') else old.get('on_since')
        return self.store.put('developer_client',identity,'',dict(config,name=config['name'].strip(),agent=config.get('agent',old.get('agent','')),
            private_notes=notes,on_since=since),expected=expected_revision,db=db)
    def synced_notes(self,connection):
        """How many highlights or comments and reading notes of a Zotero connection Memorive holds, for the settings page."""
        documents=[d for d in self.store.list('connector_document',connection['project']) if d['connection_id']==connection['id'] and d['state']=='active']
        return {'annotations':sum(1 for d in documents for a in d.get('annotations') or [] if a['text'].strip() or a['comment'].strip()),
                'notes':sum(1 for d in documents if d.get('note_key'))}
    def delete(self,client_id,expected_revision,db=None):
        """An agent that still has its configuration is told that the access is not known any more."""
        if db is None:
            with self.store.tx() as conn:
                return self.delete(client_id,expected_revision,db=conn)
        old=self.store.get('developer_client',client_id,db=db)
        if not old or old['revision']!=expected_revision:
            raise ValueError('REVISION_CONFLICT')
        db.execute("DELETE FROM objects WHERE kind IN ('developer_client',?) AND id=?",(RECEIPTS,client_id))
        return {'status':'DELETED'}
    def client(self,identity):
        c=self.store.get('developer_client',identity)
        if not c or not c['enabled']:
            raise ValueError('CLIENT_DISABLED_OR_UNKNOWN')
        return c
    def require(self,c,scope):
        if scope not in c['scopes']:
            raise ValueError('CLIENT_SCOPE_DENIED:'+scope)
    def projects_of(self,c):
        """The ids of the projects a client may use: those it lists, or all there are now for ALL_PROJECTS."""
        return [p['id'] for p in self.store.list('project')] if c['projects']==ALL_PROJECTS else c['projects']
    def project(self,c,project):
        """A project of the client, by its id. The name of one of them in its place is no id any project has, and an
        Agent told so asks capabilities for the id; any other project is one the client may not read, whether there
        is one of that id or not."""
        granted=self.projects_of(c)
        if project not in granted:
            names={p['name'].strip().casefold() for p in self.store.list('project') if p['id'] in granted}
            raise ValueError('PROJECT_NOT_FOUND' if str(project).strip().casefold() in names else 'CLIENT_PROJECT_DENIED')
    @staticmethod
    def has_connection(c,identity):
        return c['connection_ids']==ALL_CONNECTIONS or identity in c['connection_ids']
    def connection(self,c,identity):
        if not self.has_connection(c,identity):
            raise ValueError('CLIENT_CONNECTION_DENIED')
        row=self.ws.connections.connection(identity)
        self.project(c,row['project'])
        return row
    def authorize_action(self,client_id,connection_id,kind,revision=None):
        c=self.client(client_id)
        self.require(c,'automation')
        self.require(c,'model')
        self.connection(c,connection_id)
        if not self.automation()['enabled']:
            raise ValueError('AUTOMATION_DISABLED')
        if revision is not None and revision!=c['revision']:
            raise ValueError('CLIENT_GRANT_CHANGED')
        return c
    def config(self,client_id):
        c=self.client(client_id)
        command=program_command('--memo-agent',Path(__file__).with_name('agent_entry.py'))
        command+=[*workspace_arguments(self.store.root),'--client',client_id]
        return {'api_version':VERSION,'command':command,
            'mcp':{'mcpServers':{'memorive':{'command':command[0],'args':command[1:]+['--mcp']}}},'forms':forms(command+['--mcp']),
            'sdk_relative_path':'integrations/developer','client_id':client_id}
    def job_projection(self,action):
        value={k:action[k] for k in ('id','project','connection_id','client_id','kind','status','created_at','error') if k in action}
        value['cancellation']='queued_or_research_job'
        result=action.get('result') or {}
        if result.get('job_id') and action['kind'] in {'ask','agent'}:
            job=self.store.get('job',result['job_id'])
            if not job:
                return dict(value,status='UNAVAILABLE',error='JOB_HISTORY_REMOVED')
            value.update(status=job['status'],result=result,usage=job.get('usage'),elapsed_ms=job.get('elapsed_ms'),error=job.get('error'))
            if job['status']=='COMPLETE':
                thread=self.store.get('thread',result['thread_id'])
                value['answer']=next((m for m in (thread or {}).get('messages',[]) if m.get('id')==job.get('answer_id') and m['role']=='assistant'),None)
                if value['answer'] is None:
                    value['result_unavailable']='ANSWER_HISTORY_REMOVED'
        elif result:
            value['result']=result
            if action['kind'] in {'process','process_retry'}:
                d=self.store.get('connector_document',action.get('source_id',''))
                # A reimport can reuse the source id. Only follow this action's inbox item and task.
                processing=(d or {}).get('processing') or {}
                if (not result.get('item_id') or processing.get('item_id')!=result['item_id']
                        or result.get('job_id') and processing.get('job_id') and result['job_id']!=processing['job_id']):
                    return dict(value,processing=result,status='UNAVAILABLE',error='PROCESSING_STATUS_UNAVAILABLE',
                                stage='unavailable',waits_for=None,next=[])
                value['processing']=processing
                # DISPATCHED means handed to the mainline, never completed.
                value['status']={'SUCCEEDED':'COMPLETE','FAILED':'ERROR','CANCELLED':'CANCELLED','RUNNING':'RUNNING','PAUSED':'PAUSED','CANCEL_REQUESTED':'CANCELLING'}.get(processing.get('control_state'),
                    'ERROR' if processing.get('state')=='ERROR' else action['status'])
            elif action['kind']=='analysis_for_card':
                # What the desktop saw of the analysis's task (connections.observe_action): its task, the analysis and
                # the version it recorded (the card it was made from, what was read). Reading it confirms nothing.
                seen=action.get('observation') or {}
                if seen.get('results'):  # as memo.outputs: no file of this computer, the results without their paths
                    seen=dict(seen,results=[{k:v for k,v in r.items() if k!='source_path'} for r in seen['results']])
                value['analysis']=seen
                value['status']={'SUCCEEDED':'COMPLETE','FAILED':'ERROR','CANCELLED':'CANCELLED','RUNNING':'RUNNING','PAUSED':'PAUSED','CANCEL_REQUESTED':'CANCELLING'}.get(seen.get('control_state'),
                    'ERROR' if seen.get('state')=='ERROR' else action['status'])
        return task_progress.place(self.ws,action,value)
    def temporary(self,artifact_id,db):
        """Whether this is material of a temporary conversation. It stays in that conversation: no client is given it."""
        return bool((self.store.get('artifact',artifact_id,db=db) or {}).get('temporary_thread'))
    def hidden(self,parent,db):
        """Whether an excerpt a knowledge version cited is one the client being answered may not see (memo.judgment_history)."""
        return self.temporary(parent['artifact_id'],db) or self.private(parent['artifact_id'],'artifact',db)
    def private(self,identity,kind,db):
        """Whether this is what the client being answered may not see of the reader's own Zotero notes, or a note of them."""
        if kind=='artifact':
            artifact=self.store.get('artifact',identity,db=db)
            return bool(artifact and private_notes.refusal(self.store,artifact,db))
        document=self.store.get('connector_document',identity,db=db) if kind=='connector_document' else None
        connection=document and document.get('note_key') and self.store.get('connection',document['connection_id'],db=db)
        return bool(connection and private_notes.withheld(connection))
    def keep_temporary_material(self,p):
        with self.store.read() as db:
            if 'artifact_ids' in p:
                p['artifact_ids']=[i for i in p['artifact_ids'] if not self.temporary(i,db)]
            wanted=[p['evidence_id']] if 'evidence_id' in p else list(p.get('evidence_ids',()))
            wanted+=[i for r in p.get('records',()) for i in r.get('evidence_ids',())]
            for row in (db.execute('SELECT artifact_id FROM chunks WHERE id=?',(i,)).fetchone() for i in wanted):
                if row and self.temporary(row['artifact_id'],db):
                    raise ValueError('EVIDENCE_NOT_FOUND')
    def own_job(self,c,identity):
        a=self.store.get('connector_action',identity)
        if not a or a.get('client_id')!=c['id']:
            raise ValueError('CLIENT_JOB_DENIED')
        self.connection(c,a['connection_id'])
        return a
    def cancel(self,c,identity):
        with self.store.tx() as db:
            a=self.store.get('connector_action',identity,db=db)
            if not a or a.get('client_id')!=c['id']:
                raise ValueError('CLIENT_JOB_DENIED')
            if a['status']=='QUEUED':
                return self.store.put('connector_action',a['id'],a['project'],dict(a,status='CANCELLED'),db=db)
        if a['status'] in {'ERROR','CANCELLED','INTERRUPTED'}:
            return self.job_projection(a)
        result=a.get('result') or {}
        if a['kind'] in {'ask','agent'} and result.get('job_id'):
            self.ws.cancel(result['job_id'])
            return self.job_projection(a)
        raise ValueError('JOB_USE_CURRENT_TASK_CONTROLS' if a['kind'].startswith('process') or a['kind']=='analysis_for_card'
                         else 'JOB_DISPATCH_IN_PROGRESS')
    def events(self,c,cursor=0,limit=100):
        projects=self.projects_of(c)
        marks=','.join('?' for _ in projects)
        with self.store.tx() as db:
            maximum=db.execute('SELECT COALESCE(MAX(seq),0) FROM events').fetchone()[0]
            if cursor>maximum:
                raise ValueError('EVENT_CURSOR_AHEAD')
            rows=db.execute('SELECT seq,event,object_id,at,body FROM events WHERE seq>? AND event LIKE ? AND json_extract(body,?) IN ('+marks+') ORDER BY seq LIMIT ?',
                [cursor,'MEMO_PUBLIC_%','$.project',*projects,limit+1]).fetchall()
            more=len(rows)>limit
            rows=rows[:limit]
            # Events of earlier versions name the material of temporary conversations.
            told=[]
            for row in rows:
                if self.temporary(row['object_id'],db) or self.private(row['object_id'],json.loads(row['body']).get('kind'),db):
                    continue
                if row['event']=='MEMO_PUBLIC_JOB' and db.execute(
                    """SELECT 1 FROM objects j JOIN objects t
                       ON t.kind='thread' AND t.id=json_extract(j.body,'$.thread_id')
                       WHERE j.kind='job' AND j.id=? AND json_extract(t.body,'$.temporary')""",
                    (row['object_id'],)).fetchone():
                    continue
                told.append(row)
        return {'events':[{'cursor':r['seq'],'type':r['event'][12:].lower(),'id':r['object_id'],'at':r['at'],**json.loads(r['body'])} for r in told],
            'next_cursor':rows[-1]['seq'] if more else maximum,'has_more':more}
    def call(self,client_id,method,p=None):
        p=validate(method,dict(p or {}))
        c=self.client(client_id)
        with private_notes.viewing(private_notes.View(self.store,c)):
            try:
                return self.answer(c,method,p)
            except ValueError as refusal:
                # A refused job_submit is kept, so a client whose answer was lost reads it back (memo.job_lookup).
                if method=='memo.job_submit' and re.fullmatch(r'[\w-]{8,96}',p['request_id']):
                    connection=self.store.get('connection',p['connection_id']) or {}
                    task_progress.refused(self.ws,c['id'],p['request_id'],connection.get('project'),str(refusal))
                raise
    def answer(self,c,method,p):
        """The answer to a client's call, inside the view of what it may see of the reader's own Zotero notes."""
        client_id=c['id']
        if method!='memo.capabilities':
            self.require(c,METHOD_SCOPE[method])
        if 'project' in p:
            self.project(c,p['project'])
        connection=None
        if 'connection_id' in p:
            connection=self.connection(c,p['connection_id'])
        # A draft that answers a hand-off is of what the user handed over.
        if method in {'memo.search','memo.read_evidence','memo.prepare_tension','memo.work_update','memo.check_sentence'} or method=='memo.submit_draft' and not p.get('handoff_id'):
            self.keep_temporary_material(p)
        if method=='memo.capabilities':
            guide={'file':GUIDE,'location':'integrations/developer/'+GUIDE,'available':(developer_folder()/GUIDE).is_file()}
            reach=self.reach(c)
            common={'api_version':VERSION,'scopes':c['scopes'],'answer_style':answer_styles.for_agent(self.ws.user_preferences_get()),
                    'automation':self.automation()['enabled']}
            if p.get('view')=='start':
                quickstart=developer_folder().parent/'skills/memo-research/references/using-memorive.md'
                if self.ws.has_card_writer and {'automation','model'}.issubset(c['scopes']):
                    if self.ws.has_card_writer():
                        common['card_writer']={'status':'configured'}
                    else:
                        command=program_command('--memo-agent',Path(__file__).with_name('agent_entry.py'))
                        common['card_writer']={'status':'unassigned','setup_command':[
                            *command,*workspace_arguments(self.store.root),'--setup-card-cli']}
                return {**common,'visible':reach['visible'],'next':reach['next'],'guide':{**guide,'text':quickstart.read_text(encoding='utf-8')}}
            return {**common,**reach,'transport':'stdio','trust_boundary':'local_same_os_user','client_id':c['id'],
                'methods':{m:s for m,s in SCHEMAS.items() if METHOD_SCOPE[m] in c['scopes'] or m=='memo.capabilities'},
                'model_calls':'explicit model grant; existing gateway and cache',
                'cancellation':{'queued':True,'research':True,'mainline':'current_task_controls'},'scientific_approval':False,
                'guide':guide}
        if method=='memo.projects':
            granted=self.projects_of(c)
            return {'projects':[{'id':p['id'],'name':p['name']} for p in self.store.list('project') if p['id'] in granted]}
        if method=='memo.connections':
            return {'connections':[dict(id=r['id'],name=r['name'],provider=r['provider']) for r in self.store.list('connection',p['project']) if self.has_connection(c,r['id']) and r['enabled']]}
        if method=='memo.search':
            # Without the grant no model is asked, not one of this computer either, and the search does not wait for DOI services.
            # Nor when the client may read Zotero notes of the project that may not be sent.
            granted='model' in c['scopes'] and not private_notes.kept_from_models(self.ws,c,p['project'])
            config=None if granted else dict(self.ws.weights.settings(p['project'])['config'],embedding_profile_ref=None)
            return self.ws.index.search(**p,policy_config=config,may_send=granted,local=not granted)
        if method=='memo.submit_draft':
            return self.ws.submit_draft(**p, proposer={'as': 'agent', 'client_id': c['id'], 'name': c['name']})
        if method=='memo.read_evidence':
            row=self.ws.call(method,p)
            opened=evidence_call(row['project'],row['id'],row['content_hash'])
            return {'open':opened,**desktop_link(self.ws.store.root,opened['arguments']),**row}
        if method in {'memo.prepare_tension','memo.skill_context','memo.skill_answer'}:
            return self.ws.call(method,p)
        if method in PAPER_METHODS:
            found=self.ws.paper_reading.call(method,p,owner=c['id'])
            if method=='memo.check_sentence':  # the knowledge entries that cite what was read, their reasons a call away:
                # the excerpts cited, and those open reads (places, the cells the sentence names, the cells a value is derived from)
                read=found['read_scope']['cited']+[o['arguments']['evidence_id'] for o in found['open']]
                found['history']=[{'entry_id':e,'next':{'method':'memo.judgment_history','arguments':{'project':p['project'],'entry_id':e}}}
                    for e in judgment_history.citing(self.ws,p['project'],read,hidden=self.hidden)]
            return self.with_notes(c,p['project'],found) if method=='memo.paper_search' else found
        if method=='memo.paper_notes':
            return private_notes.paper_notes(self.ws,c,**p,owner=c['id'])
        if method in CARD_DRAFT_METHODS:
            return self.ws.card_drafts.agent(method,p,client=c)
        if method in PREFERENCE_METHODS:
            return SearchPreferences(self.ws).call(method,p,by={'client_id':c['id'],'name':c['name']})
        if method=='memo.events':
            return self.events(c,**p)
        if method in WORK_SCHEMAS:
            return self.work_memory(c,method,p)
        if method=='memo.judgment_history':  # without the versions that cite what the client may not see
            return judgment_history.history(self.ws,**p,hidden=self.hidden)
        if method=='memo.job_lookup':
            # A job found is read as memo.job_status reads it, refused when its connection or project was withdrawn.
            return task_progress.lookup(self.ws,c,p['request_id'],lambda a:self.job_projection(self.own_job(c,a['id'])))
        if method in {'memo.job_status','memo.job_cancel'}:
            a=self.own_job(c,p['job_id'])
            return self.job_projection(a) if method.endswith('status') else self.cancel(c,p['job_id'])
        if method=='memo.job_submit':
            c=self.authorize_action(client_id,connection['id'],p['kind'])
            if not re.fullmatch(r'[\w-]{8,96}',p['request_id']):
                raise ValueError('REQUEST_ID_INVALID')
            return self.job_projection(self.ws.connections.queue(**p,client_id=client_id,grant_revision=c['revision']))
        routes={'memo.import_preview':'connector.preview','memo.import_commit':'connector.commit','memo.outputs':'connector.outputs',
            'memo.export':None,'memo.writeback_prepare':'connector.writeback_prepare','memo.writeback_ack':'connector.writeback_ack'}
        if method=='memo.export':
            return self.ws.connections.export(**p)
        return self.ws.connections.companion(routes[method],p)
    def with_notes(self,c,project,found):
        """A paper search's papers with how many of the reader's own Zotero notes of each the client may read."""
        counts=private_notes.counts(self.ws,c,project)
        for paper in found['papers']:
            if counts.get(paper['paper_id']):
                paper['private_notes']=counts[paper['paper_id']]
                paper['next'].append({'method':'memo.paper_notes','arguments':{'project':project,'paper_id':paper['paper_id']}})
        return found
    def reach(self,c):
        """What capabilities says of what this client sees and may not do: the papers and connections it can use in each
        of its projects (counted only; papers only for a client that may read them), the methods its permissions leave
        out, and what to do when it has no project or no paper."""
        names={p['id']:p['name'] for p in self.store.list('project')}
        reads='read' in c['scopes']
        projects=[{'id':i,'name':names[i],'papers':len(self.ws.paper_reading.papers(i)) if reads else 0,
                   'connections':sum(self.has_connection(c,r['id']) and r['enabled'] for r in self.store.list('connection',i)),
                   **({'private_notes':sum(n.values())} if reads and (n:=private_notes.counts(self.ws,c,i)) else {})}
                  for i in self.projects_of(c) if i in names]
        unavailable=[{'method':m,'reason':'scope_not_granted:'+METHOD_SCOPE[m],
                      'how':f"Ask the user to give this client the '{METHOD_SCOPE[m]}' permission in {WHERE_GRANTED}."}
                     for m in SCHEMAS if m!='memo.capabilities' and METHOD_SCOPE[m] not in c['scopes']]
        later=[]
        if not projects:
            later.append({'method':'memo.capabilities','arguments':{},
                'why':f'No project is given to this client. Ask the user to give it a project in {WHERE_GRANTED}, then call again.'})
        elif reads and not any(p['papers'] for p in projects) and 'import' in c['scopes'] and any(p['connections'] for p in projects):
            later.extend({'method':'memo.connections','arguments':{'project':p['id']},
                          'why':'Choose an available connection, then preview the files the user selected with memo.import_preview.'}
                         for p in projects if p['connections'])
        elif reads and not any(p['papers'] for p in projects):
            later.append({'method':'memo.capabilities','arguments':{},
                'why':"The projects of this client hold no papers. Ask the user to add papers to a project on Memorive's research page, then call again."})
        return {'visible':{'projects':projects},'unavailable':unavailable,'next':later}
    def work_memory(self,c,method,p):
        if method in {'memo.work_list','memo.work_report'}:
            granted=self.projects_of(c)
            projects=[p['project']] if 'project' in p else [i['id'] for i in self.store.list('project') if i['id'] in granted]
            return self.work.works(projects,p.get('status')) if method=='memo.work_list' else self.work.report(projects)
        if method=='memo.work_update':
            if any(r.get('evidence_ids') for r in p.get('records',())):
                self.require(c,'read')
            return self.work.update(by={'client_id':c['id'],'name':c['name']},**p)
        return {'memo.work_resume':self.work.resume,'memo.work_search':self.work.search}[method](**p)
    def desktop(self,method,p):
        return {'memo.developer_state':self.state,'memo.developer_save':self.save,'memo.developer_delete':self.delete,'memo.automation_save':self.save_automation,'memo.developer_config':self.config}[method](**p)
