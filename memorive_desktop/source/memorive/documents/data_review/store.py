"""Durable review state and immutable report publication beside Core jobs.

In the paper's folder of a job (DATA_FILES.md, "Paper folders"):
  checks/data.md, checks/data.jsonl     the job's current data review: for people, and one line per finding
  checks/logic.md, checks/logic.jsonl   the same for the logic review; written again when a newer one is published
  checks/history/<report id>.md, .json  each report as it was published: the files the job binds, never changed
  review.jsonl                          what the user wrote about the findings (dispositions), lines only added
Reports published before these names stay where they are (<report id>.md beside the products) and are read there.
The review database is the index: a disposition is written to review.jsonl before its row is committed, and
bring_up_notes() at the service's start gives the database what the files hold and the files what only the
database holds.
"""
from __future__ import annotations
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import uuid
from memorive.documents.data_review.engine import digest
from memorive.platform.records.lines import append, encode_line, read_lines, undo_on_error, write_atomic

CHECKS, HISTORY, NOTES = 'checks', 'history', 'review.jsonl'
NOTE_SCHEMA = 1
_NOTE_OWN = ('id', 'kind', 'schema', 'at', 'by')  # fields of a line of review.jsonl (DATA_FILES.md, "Line records")

def now():return datetime.now(timezone.utc).isoformat()
def packed(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def atomic(path:Path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    data=value if isinstance(value,bytes) else (packed(value)+'\n').encode('utf-8')
    with temporary.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary,path)

TERMINAL={'COMPLETED','COMPLETED_LIMITED','SKIPPED','CANCELLED','FAILED','UNCERTAIN'}
def initial_state(selected:bool):return 'WAITING_INPUT' if selected else 'SKIPPED'

class ReviewStore:
    def __init__(self,core_root):
        self.root=Path(core_root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'literature_review.sqlite3'
        self._states={}
        self._states_lock=threading.Lock()
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS review_jobs(job_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS review_reports(report_id TEXT PRIMARY KEY,job_id TEXT NOT NULL,kind TEXT NOT NULL,state TEXT NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS review_events(sequence INTEGER PRIMARY KEY AUTOINCREMENT,job_id TEXT NOT NULL,kind TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS review_dispositions(operation_id TEXT PRIMARY KEY,report_id TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS review_cache(cache_key TEXT PRIMARY KEY,payload TEXT NOT NULL);''')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        try:
            with db:
                yield db
        finally:
            db.close()
    def create(self,job_id,*,item_id,source_sha256,config,logic_selected,source_name=''):
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,191}',job_id):
            raise ValueError('REVIEW_JOB_ID_INVALID')
        value=dict(schema_version='LiteratureReviewJob-v1',job_id=job_id,item_id=item_id,source_sha256=source_sha256,source_name=source_name,
                   config=deepcopy(config),logic_selected=bool(logic_selected),data_state='WAITING_INPUT',logic_state=initial_state(logic_selected),
                   mainline_complete=False,mainline_receipt=None,logic_attempt=1,paused=False,cancel_requested=False,
                   data_report_id=None,logic_report_id=None,created_at=now(),updated_at=now(),revision=0)
        value['intent_sha256']=digest({k:value[k] for k in ('item_id','source_sha256','config','logic_selected')})
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM review_jobs WHERE job_id=?',(job_id,)).fetchone()
            if row:
                old=json.loads(row['payload'])
                if old['intent_sha256']!=value['intent_sha256']:
                    raise ValueError('REVIEW_SNAPSHOT_REPLAY_CONFLICT')
                return old
            db.execute('INSERT INTO review_jobs VALUES(?,?,?)',(job_id,0,packed(value)))
            self._event(db,job_id,'CREATED',{'logic_selected':logic_selected,'intent_sha256':value['intent_sha256']})
        return value
    @staticmethod
    def _event(db,job_id,kind,value):
        db.execute('INSERT INTO review_events(job_id,kind,created_at,payload) VALUES(?,?,?,?)',(job_id,kind,now(),packed(value)))
    def get(self,job_id):
        with self.connect() as db:
            row=db.execute('SELECT payload FROM review_jobs WHERE job_id=?',(job_id,)).fetchone()
        return json.loads(row['payload']) if row else None
    def jobs(self):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM review_jobs ORDER BY rowid').fetchall()
        return [json.loads(r['payload']) for r in rows]
    def states(self):
        """Every job, in the order of jobs(), for the scheduler that asks several times a second.

        A payload is read and decoded only when its stored revision differs from the one seen last time
        (every update raises it). The values are shared between calls: read them, never change them.
        """
        with self._states_lock,self.connect() as db:
            rows=db.execute('SELECT job_id,revision FROM review_jobs ORDER BY rowid').fetchall()
            for row in rows:
                if self._states.get(row['job_id'],(None,None))[0]!=row['revision']:
                    fresh=db.execute('SELECT revision,payload FROM review_jobs WHERE job_id=?',(row['job_id'],)).fetchone()
                    self._states[row['job_id']]=(fresh['revision'],json.loads(fresh['payload']))
            return [self._states[row['job_id']][1] for row in rows]
    def update(self,job_id,event,changes,*,expected_revision=None):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT payload FROM review_jobs WHERE job_id=?',(job_id,)).fetchone()
            if not row:
                raise ValueError('REVIEW_JOB_NOT_FOUND')
            value=json.loads(row['payload'])
            if expected_revision is not None and value['revision']!=expected_revision:
                raise ValueError('REVIEW_VERSION_CONFLICT')
            if set(changes)&{'job_id','item_id','source_sha256','source_name','intent_sha256','config','logic_selected','created_at'}:
                raise ValueError('REVIEW_SNAPSHOT_IMMUTABLE')
            value.update(deepcopy(changes))
            value['revision']+=1
            value['updated_at']=now()
            db.execute('UPDATE review_jobs SET revision=?,payload=? WHERE job_id=?',(value['revision'],packed(value),job_id))
            self._event(db,job_id,event,{'revision':value['revision'],'changes':changes})
        return value
    def cache(self,key,value=None):
        with self.connect() as db:
            if value is not None:
                db.execute('INSERT OR IGNORE INTO review_cache VALUES(?,?)',(key,packed(value)))
            row=db.execute('SELECT payload FROM review_cache WHERE cache_key=?',(key,)).fetchone()
        return json.loads(row['payload']) if row else None
    def publish(self,job_id,report,*,products,binder):
        from memorive.documents.workflow.contracts import CoreArtifact
        value=deepcopy(report)
        report_id=value['report_id']
        kind=value['kind']
        if kind not in {'DATA','LOGIC'} or not re.fullmatch(r'[a-z]+-[A-Fa-f0-9]{24,64}',report_id):
            raise ValueError('REVIEW_REPORT_ID_INVALID')
        if value.get('report_sha256')!=digest({k:v for k,v in value.items() if k!='report_sha256'}):
            raise ValueError('REVIEW_REPORT_HASH_INVALID')
        state=self.get(job_id)
        root=self.paper_folder(products,state)
        history=root/CHECKS/HISTORY
        if (root/(report_id+'.md')).exists() or (root/(report_id+'.json')).exists():
            history=root  # published halfway by an earlier version: its bindings name these paths, which never move
        history.mkdir(parents=True,exist_ok=True)
        prefix='core-data-review' if kind=='DATA' else 'core-logic-review'
        paths=[(prefix+'-'+report_id,history/(report_id+'.md'),'CORE_'+kind+'_REVIEW',render(report).encode('utf-8')),
               (prefix+'-record-'+report_id,history/(report_id+'.json'),'CORE_'+kind+'_REVIEW_RECORD',(packed(report)+'\n').encode('utf-8'))]
        with self.connect() as db:
            old=db.execute('SELECT payload FROM review_reports WHERE report_id=?',(report_id,)).fetchone()
            if old and json.loads(old['payload'])!=value:
                raise ValueError('REVIEW_REPORT_IMMUTABLE_CONFLICT')
            db.execute('INSERT OR IGNORE INTO review_reports VALUES(?,?,?,?,?)',(report_id,job_id,kind,'STAGING',packed(value)))
        # Re-entering after failure only publishes already saved bytes; no inference.
        for artifact_id,path,artifact_kind,raw in paths:
            if path.exists():
                if path.read_bytes()!=raw:
                    raise ValueError('REVIEW_REPORT_FILE_CONFLICT')
            else:
                atomic(path,raw)
            display_name=render(value).splitlines()[0].removeprefix('# ') if value.get('language_context') else ('数据分析摘要' if kind=='DATA' else '逻辑分析报告')
            binder(CoreArtifact(artifact_id,artifact_kind,path,digest(raw),display_name))
        self.write_current(root,value)
        with self.connect() as db:
            db.execute("UPDATE review_reports SET state='PUBLISHED' WHERE report_id=?",(report_id,))
            self._event(db,job_id,'REPORT_PUBLISHED',{'report_id':report_id,'kind':kind,'sha256':value['report_sha256']})
        return self.update(job_id,'REPORT_READY',{('data_report_id' if kind=='DATA' else 'logic_report_id'):report_id,
                                               ('data_state' if kind=='DATA' else 'logic_state'):value['status']})
    @staticmethod
    def paper_folder(products,state,make=True):
        """The paper's folder among a job's products, where its checks and the user's notes on them lie."""
        root=Path(products)
        if make:
            root.mkdir(parents=True,exist_ok=True)
        if state and state.get('source_name'):
            from memorive.platform.folders.policy import document_folder
            root=document_folder(root,paper_id='DOC_'+state['source_sha256'][:16].upper(),title=Path(state['source_name']).stem)
            if make:
                root.mkdir(parents=True,exist_ok=True)
        return root
    @staticmethod
    def write_current(root,report):
        """checks/data.md and data.jsonl (logic.md, logic.jsonl): the report just published, for people and agents."""
        name='data' if report['kind']=='DATA' else 'logic'
        head=dict({k:v for k,v in report.items() if k!='findings'},id=report['report_id'],kind='report',review_kind=report['kind'])
        # A finding's own kind (CONDITIONAL_NUMERIC_INCONSISTENCY ...) is kept as finding_kind.
        lines=encode_line(head)+b''.join(encode_line(dict({k:v for k,v in f.items() if k!='kind'},id=f['finding_id'],kind='finding',
                                                          **({'finding_kind':f['kind']} if 'kind' in f else {})))
                                         for f in report['findings'])
        # Both or neither: data.md that cannot be replaced (a viewer holds it open) puts data.jsonl back.
        current=root/CHECKS/(name+'.jsonl')
        before=current.read_bytes() if current.exists() else None
        write_atomic(current,lines,journal=False)
        try:
            write_atomic(root/CHECKS/(name+'.md'),render(report).encode('utf-8'),journal=False)
        except BaseException:
            if before is None:
                current.unlink(missing_ok=True)
            else:
                write_atomic(current,before,journal=False)
            raise
    def report(self,report_id):
        with self.connect() as db:
            row=db.execute("SELECT payload FROM review_reports WHERE report_id=? AND state='PUBLISHED'",(report_id,)).fetchone()
        if not row:
            raise ValueError('REVIEW_REPORT_NOT_PUBLISHED')
        return json.loads(row['payload'])
    def dispositions(self,report_id):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM review_dispositions WHERE report_id=? ORDER BY created_at,operation_id',(report_id,)).fetchall()
        return [json.loads(row['payload']) for row in rows]
    def source_status(self,report,state=None):
        """Whether a report still holds. state: its job's, if the caller has it (states())."""
        state=state or self.get(report['source_id']) or {}
        latest=state.get('data_report_id' if report['kind']=='DATA' else 'logic_report_id')
        data_changed=report['kind']=='LOGIC' and report.get('data_report_id')!=state.get('data_report_id')
        return {'stale':bool(state.get('stale') or (latest and latest!=report['report_id']) or data_changed),
                'data_version_superseded':bool(data_changed),'latest_report_id':latest}
    def disposition(self,report_id,*,finding_id,action,reason,evidence,operation_id,products=None):
        """What the user says about a finding. products: the products folder of the report's job; the note is
        written to the paper's review.jsonl there before its row (without it, to the database only)."""
        report=self.report(report_id)
        if finding_id not in {f['finding_id'] for f in report['findings']}:
            raise ValueError('REVIEW_FINDING_NOT_FOUND')
        if action not in {'EXPLAINED','CONFIRMED_REPORT_ISSUE','NEEDS_MATERIAL','DEFERRED','REOPENED'}:
            raise ValueError('REVIEW_DISPOSITION_INVALID')
        if not isinstance(reason,str) or not reason.strip() or len(reason)>4000:
            raise ValueError('REVIEW_REASON_REQUIRED')
        if not isinstance(evidence,str) or len(evidence)>8000 or (action=='EXPLAINED' and not evidence.strip()):
            raise ValueError('REVIEW_EXPLANATION_EVIDENCE_REQUIRED')
        value=dict(report_id=report_id,report_sha256=report['report_sha256'],finding_id=finding_id,action=action,reason=reason,evidence=evidence,operation_id=operation_id)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            prior=db.execute('SELECT payload FROM review_dispositions WHERE operation_id=?',(operation_id,)).fetchone()
            if prior:
                previous=json.loads(prior['payload'])
                if any(previous[k]!=v for k,v in value.items()):
                    raise ValueError('REVIEW_DISPOSITION_IDEMPOTENCY_CONFLICT')
                return previous
            value['created_at']=now()
            db.execute('INSERT INTO review_dispositions VALUES(?,?,?,?)',(operation_id,report_id,value['created_at'],packed(value)))
            if products is not None:
                with undo_on_error():  # the file first; a commit that fails puts it back
                    self.write_note(self.paper_folder(products,self.get(report['source_id'])),value)
                    db.commit()
        return value
    @staticmethod
    def write_note(folder,value):
        # A line record: the disposition as the database keeps it, with the fields every line has.
        append(folder/NOTES,dict(value,id=value['operation_id'],kind='disposition',schema=NOTE_SCHEMA,at=value['created_at'],
                                 by={'as':'user','who':'user'}))
    def bring_up_reports(self,jobs,products_of):
        """The jobs of a data review the database does not have (it was deleted, or moved aside as damaged), made
        again from their papers' folders. jobs: (job_id, register) of each document job with a data review step;
        register() makes the job's row as when it started (ReviewService.register). Its reports are those of
        checks/history/*.json (and <report id>.json beside them, from an earlier version), each taken only with its
        report_sha256 and its job; the current ones are those checks/data.jsonl and logic.jsonl name. A job whose
        products cannot be reached now (a location offline) is passed over: the next start looks again. A job with no
        report there is left: its review had not published anything."""
        restored,problems=0,[]
        known={job['job_id'] for job in self.jobs()}
        for job_id,register in jobs:
            if job_id in known:
                continue
            try:
                products=Path(products_of(job_id))
                found={}
                for path in sorted([*products.glob('*/'+CHECKS+'/'+HISTORY+'/*.json'),*products.glob('*/*.json')]):
                    if not re.fullmatch(r'[a-z]+-[A-Fa-f0-9]{24,64}\.json',path.name):
                        continue
                    try:
                        value=json.loads(path.read_text(encoding='utf-8'))
                        whole=(isinstance(value,dict) and value.get('report_sha256')==digest({k:v for k,v in value.items() if k!='report_sha256'})
                               and value.get('source_id')==job_id and value.get('kind') in {'DATA','LOGIC'} and value.get('report_id')==path.stem)
                    except (OSError,ValueError):
                        whole=False
                    if not whole:
                        problems.append(f'REVIEW_REPORT_FILE_NOT_TAKEN:{path.parent.name}/{path.name}')
                        continue
                    found[value['report_id']]=(value,path.parent.parent if path.parent.name==HISTORY else path.parent)
            except (OSError,ValueError):
                continue
            if not found:
                continue
            register()
            changes={}
            with self.connect() as db:
                for report_id,(value,_root) in found.items():
                    db.execute('INSERT OR IGNORE INTO review_reports VALUES(?,?,?,?,?)',(report_id,job_id,value['kind'],'PUBLISHED',packed(value)))
            for kind,name in (('DATA','data'),('LOGIC','logic')):
                of_kind=[(report_id,root) for report_id,(value,root) in found.items() if value['kind']==kind]
                if not of_kind:
                    continue
                current=None
                for report_id,root in of_kind:
                    try:
                        head=read_lines(root/(name+'.jsonl')).records[:1]
                    except OSError:
                        head=[]
                    if head and head[0].get('id') in found:
                        current=head[0]['id']
                current=current or sorted(of_kind)[-1][0]
                key='data' if kind=='DATA' else 'logic'
                changes.update({key+'_report_id':current,key+'_state':found[current][0]['status']})
            self.update(job_id,'REPORTS_BROUGHT_UP_FROM_FILES',changes)
            restored+=len(found)
        return {'restored':restored,'problems':problems}
    def bring_up_notes(self,products_of):
        """The database as the review.jsonl files say, and those files written for notes only the database holds.
        products_of(job_id): the products folder of a job; one that cannot be reached now (a storage location
        offline) is passed over. Returns what was done."""
        restored,exported,problems=0,0,[]
        with self.connect() as db:
            reports=db.execute("SELECT report_id,job_id FROM review_reports WHERE state='PUBLISHED' ORDER BY report_id").fetchall()
        folders={}
        for row in reports:
            if row['job_id'] not in folders:
                try:
                    folder=self.paper_folder(products_of(row['job_id']),self.get(row['job_id']),make=False)
                    folders[row['job_id']]=folder if folder.is_dir() else None  # products gone: nothing to read or write
                except (OSError,ValueError):
                    folders[row['job_id']]=None
        for folder in sorted({f for f in folders.values() if f is not None},key=str):
            # One paper's file that cannot be read or written now does not stop the service: the next start tries again.
            try:
                found=read_lines(folder/NOTES)
                problems+=[f'{p}:{folder.name}/{NOTES}' for p in found.problems]
                notes=[line for line in found.records if line.get('kind')=='disposition' and all(
                    isinstance(line.get(k),str) for k in ('report_id','created_at','finding_id','action'))]
                problems+=[f"NOTE_LINE_NOT_USED:{line['id']}:{folder.name}/{NOTES}" for line in found.records if line not in notes]
                filed={line['id'] for line in found.records}
                with self.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    for line in notes:
                        value={k:v for k,v in line.items() if k not in _NOTE_OWN}
                        if db.execute('INSERT OR IGNORE INTO review_dispositions VALUES(?,?,?,?)',
                                      (line['id'],value['report_id'],value['created_at'],packed(value))).rowcount:
                            restored+=1
                    ids=[r['report_id'] for r in reports if folders[r['job_id']]==folder]
                    marks=','.join('?'*len(ids))
                    for kept in db.execute(f'SELECT operation_id,payload FROM review_dispositions WHERE report_id IN ({marks}) '
                                           'ORDER BY created_at,operation_id',ids).fetchall():
                        if kept['operation_id'] not in filed:
                            self.write_note(folder,json.loads(kept['payload']))
                            exported+=1
            except (OSError,ValueError,sqlite3.Error) as error:
                problems.append(f'NOTES_NOT_BROUGHT_UP:{type(error).__name__}:{folder.name}/{NOTES}')
        return {'restored':restored,'exported':exported,'problems':problems}
    def public(self,job_id):
        value=self.get(job_id)
        if not value:
            return None
        public_keys={'schema_version','job_id','item_id','source_sha256','logic_selected','data_state','logic_state',
            'mainline_complete','logic_attempt','paused','cancel_requested','data_report_id','logic_report_id',
            'created_at','updated_at','revision','segment_count','completed_segments','reason_code','data_reason_code','stale'}
        result={k:v for k,v in value.items() if k in public_keys}
        model=value.get('config',{}).get('nodes',{}).get('E2_LOGIC_REVIEW',{}).get('execution_profile',{}).get('model',{})
        result['model_label']=' · '.join(str(model[k]) for k in ('model_name','thinking_mode') if model.get(k))
        for kind in ('data','logic'):
            report_id=value.get(kind+'_report_id')
            if report_id:
                report=self.report(report_id)
                changes=self.dispositions(report_id)
                latest={r['finding_id']:r for r in changes}
                open_findings=[f for f in report['findings'] if latest.get(f['finding_id'],{}).get('action')!='EXPLAINED']
                result[kind+'_report']={k:report.get(k) for k in ('report_id','kind','status','color','scope','report_sha256')}
                result[kind+'_report'].update(human_disposition_count=len(changes),unresolved_findings=len(open_findings),
                    source_stale=bool(value.get('stale')),stale=bool(value.get('stale')),machine_color_preserved=True)
                result[kind+'_report'].update(self.source_status(report))
        return result

def render(report):
    if report.get("language_context"):
        from memorive.platform.language.source_reports import render as render_source_report
        return render_source_report(report)
    return render_legacy(report)

def render_legacy(report):  # COMPATIBILITY (兼容): reports saved without a language
    heading='数据分析摘要' if report['kind']=='DATA' else '逻辑分析报告'
    colors={'GREEN':'已检查范围未见重要疑点','YELLOW':'存在需要澄清的疑点','RED':'存在重要疑点，建议优先复核',None:'核查受限；没有风险色结论'}
    lines=[f'# {heading}','',colors[report.get('color')],f'状态：{report["status"]}',f'报告：{report["report_id"]}',
           f'来源 SHA-256：{report["source_sha256"]}','','## 已检查范围','',json.dumps(report['scope'],ensure_ascii=False,sort_keys=True,indent=2),'',
           '本报告为派生复核意见。统计相容不证明实验真实发生，不相容不判断作者动机。最终科研判断由人完成。','']
    if report.get('descriptions'):
        d=report['descriptions'];lines+=['## 数值描述','',f'共提取 {d["record_count"]} 个数值对象、{d["table_count"]} 个表格；最小值 {d["minimum"]}，最大值 {d["maximum"]}。',
            '这些对象可能来自不同研究量，不代表同一研究样本。重复值与末位分布仅作描述。','',
            '| 原样数值 | 原文位置 | 单位字面值 |','| --- | --- | --- |']
        for r in report['records']:
            lines.append(f'| {r["raw"]} | L{r["source"]["line"]}:C{r["source"]["column"]} | {r["unit_literal"]} |')
        lines+=['']
    if report.get('numeric_blocks'):
        lines+=['## 数值列与格式摘要','','以下仅按原文列分组，不推断同一研究样本或合并实验单位。','']
        for column in report['numeric_blocks']['table_columns']:
            lines+=[f'- L{column["header_line"]} / {column["header_literal"]}：{column["record_count"]} 个数值；范围 {column["minimum"]} — {column["maximum"]}。']
        lines+=['',f'字面加减对：{len(report["numeric_blocks"]["plus_minus_pairs"])}；未据此推断 SD/SE 类型。','']
    global_review=report.get('scope',{}).get('global_relationship_check')
    if global_review:
        lines+=['## 跨章节关系检查','',{'FULL_SOURCE_CHECKED':'全文原文已在同一次请求联合检查。','CHECKED':'分段后已另行核验跨段原文关系。','LIMITED':'全局关系检查受限。','NOT_RUN':'全局关系检查未完成。'}.get(global_review['status'],global_review['status']),'']
        for relation in global_review.get('checks',[]):
            lines+=[relation['relation'],relation['reasoning'],'']
            for citation in relation['citations']:
                lines+=[f'> L{citation["line"]}：{citation["quote"]}','']
    labels={'COMPATIBLE':'给定条件下相容','INCONSISTENT':'给定条件下不相容','INSUFFICIENT_INFORMATION':'信息不足','INPUT_ERROR':'输入问题','NOT_APPLICABLE':'不适用'}
    for check in report.get('checks',[]):
        lines += [f'### {check["rule_id"]} · {labels.get(check["status"],check["status"])}','']
        if check.get('calculation',{}).get('formula'):
            lines+=['计算：'+check['calculation']['formula'],'']
        if check.get('missing'):
            lines+=['缺少参数：'+', '.join(check['missing']),'']
        if check.get('reason'):
            lines+=['输入说明：'+check['reason'],'']
        lines+=['```json',json.dumps(check,ensure_ascii=False,sort_keys=True,indent=2),'```','']
    for finding in report.get('findings',[]):
        lines += [f'### {finding.get("claim") or finding["finding_id"]}','',finding.get('reasoning') or finding.get('statement',''),'']
        if finding.get('alternative_explanation'):
            lines+=['解释与反例：'+finding['alternative_explanation'],'']
        if report.get('decision_policy_version') and finding.get('escalation_limited'):
            lines+=['分级受限说明：'+finding['escalation_limited'],'']
        for reference in finding.get('citations',[]):
            lines += [f'> L{reference["line"]}：{reference["quote"]}','']
    if report.get('missing_parameters'):
        lines+=['## 缺少参数','',json.dumps(report['missing_parameters'],ensure_ascii=False,sort_keys=True,indent=2)]
    return '\n'.join(lines)+'\n'
