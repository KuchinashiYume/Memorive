"""Transactional local history; model providers never own it. Kinds kept in files (DATA_FILES.md) are
written just before a transaction commits (files: platform/records DataFiles, from
file_kinds.data_files), and a failure there rolls it back. At start bring_up_to_files gives the
database what the files hold beyond it; rebuild_from_files makes those rows again from the files
alone.
"""
import json, os, sqlite3, hashlib, uuid,time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from memorive.platform.language.text import choose
from memorive.platform.windows_paths import windows_io_path

CONTEXT_CHARS=40000  # how many characters a research question's request may hold, unless the user sets another number

def now(): return datetime.now(timezone.utc).isoformat()
def uid(prefix): return prefix+uuid.uuid4().hex
def packed(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(value): return hashlib.sha256((value if isinstance(value,bytes) else packed(value).encode('utf-8'))).hexdigest()

class _Connection(sqlite3.Connection):
    """A connection that carries the records of kinds kept in files that its transaction put."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.pending={}
        self.restored=set()  # (kind, id) written by Store.restore in this transaction
        self.forgetting=False  # Store.forgetting: this transaction makes the user's text go
        self.forgotten={}  # while forgetting: (kind, id) -> the body put, or None when deleted, of every row changed

def rows_behind(files,db,scan):
    """Rows of kinds kept in files that hold more than their files: their revisions by (kind, id), and the
    "kind:id" of those ahead, sorted. db may be a connection that only reads."""
    kinds=sorted(files.kinds)
    marks=','.join('?'*len(kinds))
    rows=db.execute(f'SELECT kind,id,revision,body FROM objects WHERE kind IN ({marks})',kinds).fetchall() if kinds else []
    held=dict(scan.deleted)  # a deletion the files hold counts as holding the row's revision
    held.update({key:entry.revision for key,(entry,_path) in scan.entries.items()})
    revisions={(r['kind'],r['id']):r['revision'] for r in rows if files.keeps(r['kind'],json.loads(r['body']),db)}
    return revisions,sorted(f'{k}:{i}' for (k,i),revision in revisions.items() if held.get((k,i),0)<revision)


class Store:
    def __init__(self,root,*,lifecycle_clock=None,language=lambda: 'zh-CN',files=None):
        """language: returns the language the first project of a new workspace is named in. files: the DataFiles
        of the data folder this workspace belongs to, or None (a workspace outside a data folder, as in tests)."""
        self.files=files
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'research_workspace_v1.sqlite3'
        self.lifecycle_clock=lifecycle_clock or time.time
        self._watched=()  # set once the tables exist: (kind, table, column) of the tables kinds watch (FileKind.watches)
        self._start_problems=[]  # what settling found while a new database was filled from the files
        self._start_undone=set()  # the records it undid
        settled=[]
        with self.tx() as db:
            db.executescript('''
              CREATE TABLE IF NOT EXISTS objects(kind TEXT NOT NULL,id TEXT NOT NULL,project TEXT NOT NULL,
                body TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,updated TEXT NOT NULL,PRIMARY KEY(kind,id));
              CREATE INDEX IF NOT EXISTS objects_scope ON objects(kind,project,updated);
              CREATE INDEX IF NOT EXISTS waiting_card_drafts ON objects(kind,updated DESC,id)
                WHERE kind='card_draft' AND json_extract(body,'$.state')='RECEIVED';
              CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,event TEXT NOT NULL,
                object_id TEXT NOT NULL,at TEXT NOT NULL,body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY,artifact_id TEXT NOT NULL,project TEXT NOT NULL,
                text TEXT NOT NULL,line_start INTEGER,line_end INTEGER,page INTEGER,hash TEXT NOT NULL);
              CREATE INDEX IF NOT EXISTS chunks_scope ON chunks(project,artifact_id);
            ''')
            # executescript commits the prior transaction; reacquire before defaults.
            db.execute('BEGIN IMMEDIATE')
            from memorive.research.workspace.conversation_storage import bootstrap
            bootstrap(db,self.lifecycle_clock())
            if self.files is not None and db.execute('SELECT 1 FROM objects LIMIT 1').fetchone() is None:
                # A new database next to data files (the database was deleted, or moved aside as damaged): the
                # records come from the files before any default is made, so no default overwrites one. A write
                # that a crash stopped is settled first, from the earlier versions the files keep, so that the
                # new database does not take half of it.
                scan=self.files.scan()
                undone,settled,self._start_problems,held=self._settle_unfinished(db,scan,fresh=True)
                self._start_undone=undone
                if held:
                    # Which records that write touched is unknown: a database filled now would take half of it,
                    # and one left empty would get defaults written over the real files. Next start.
                    raise ValueError('UNFINISHED_WRITE_NOT_READ')
                for key,(entry,_path) in scan.entries.items():
                    if key not in undone:
                        self.restore(entry,db)
                self._start_problems=self._start_problems+self.files.problems_since(scan)  # found while restoring
            settings=self.get('settings','default',db=db)
            if settings is None:
                self.put('settings','default','',{'profile_ref':None,'memory_enabled':True,'use_recent_interests':False,
                    'context_chars':CONTEXT_CHARS,'context_default':CONTEXT_CHARS,'recent_messages':8,'agent':'codex','default_project':'default',
                    'bridge_enabled':False,'bridge_port':0},db=db)
            elif 'context_default' not in settings:
                # COMPATIBILITY (兼容): the default was 24000 before; it moves once, a number the user set stays.
                self.put('settings','default','',dict(settings,context_default=CONTEXT_CHARS,
                    context_chars=CONTEXT_CHARS if settings['context_chars']==24000 else settings['context_chars']),db=db)
            if self.get('project','default',db=db) is None:
                name=choose(language(),'默认研究项目','Default research project','既定の研究プロジェクト')  # the user's to rename
                self.put('project','default','default',{'name':name,'vault':None,'index_epoch':0},db=db)
        for note in settled:
            note.unlink(missing_ok=True)
        if self.files is not None:
            self._watched=tuple((kind.kind,table,column) for kind in self.files.kinds.values()
                                for table,column in sorted((getattr(kind,'watches',None) or {}).items()))

    @contextmanager
    def tx(self):
        db=sqlite3.connect(self.path,timeout=15,isolation_level=None,factory=_Connection)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        db.execute('PRAGMA journal_mode=WAL')
        # Pages a write frees are zeroed: a conversation row is rewritten many times while it is answered, and an
        # earlier version of it must not stay in free space after the user has it forgotten.
        db.execute('PRAGMA secure_delete=ON')
        if self._watched:
            # Tables that code writes with SQL of its own (excerpts in six places, the archive state of conversations):
            # triggers note whose rows changed, and those records are written to their files with the transaction.
            script=['CREATE TEMP TABLE IF NOT EXISTS changed_rows(kind TEXT NOT NULL,id TEXT NOT NULL,PRIMARY KEY(kind,id));']
            for kind,table,column in self._watched:
                for event,rows in (('INSERT',('new',)),('DELETE',('old',)),('UPDATE',('old','new'))):
                    values=','.join(f"('{kind}',{row}.{column})" for row in rows)
                    script.append(f"CREATE TEMP TRIGGER IF NOT EXISTS watch_{kind}_{table}_{event.lower()} AFTER {event} ON main.{table} "
                                  f"BEGIN INSERT OR IGNORE INTO changed_rows VALUES{values}; END;")
            db.executescript('\n'.join(script))
        db.execute('BEGIN IMMEDIATE')
        try:
            yield db
            if self._watched:
                self._pend_changed_rows(db)
            if not db.pending:
                db.commit()
            else:
                from memorive.platform.records.lines import undo_on_error
                # Files first: a crash after them and before the commit leaves the files ahead, and the next start
                # brings the database up to them. An error in either puts the files back as they were. A write of
                # several records is noted first, so that a start after a crash in its middle takes all of it or
                # none (_settle_unfinished).
                note=self._note_unfinished(db.pending.values()) if len(db.pending)>1 else None
                state=None
                try:
                    with undo_on_error() as state:
                        written=self.files.write_files(list(db.pending.values()),db,forget=db.forgetting)
                        db.commit()
                except BaseException:
                    # The files are back as they were: the note would undo a later write that has the same records.
                    if note is not None and getattr(state,'undone',False):
                        note.unlink(missing_ok=True)  # a start may have settled it already
                    raise
                if note is not None:
                    note.unlink(missing_ok=True)  # a start may have settled it already
                self.files.update_catalog(written)
            if db.forgetting:
                # Pages the change freed are zeroed (secure_delete); the log of earlier page versions is emptied.
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            if db.forgotten:
                self._scrub_backups(db.forgotten)
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def read(self):
        # Readers neither request the writer reservation nor change journal mode.
        db=sqlite3.connect(self.path,timeout=15,isolation_level=None)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        db.execute('BEGIN')
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self,kind,identity,*,db=None):
        if db is None:
            with self.read() as conn:
                return self.get(kind,identity,db=conn)
        row=db.execute('SELECT body,revision FROM objects WHERE kind=? AND id=?',(kind,identity)).fetchone()
        value=dict(json.loads(row['body']),id=identity,revision=row['revision']) if row else None
        if value is not None and kind=='thread':
            from memorive.research.workspace.conversation_storage import overlay
            from memorive.research.workspace.answer_versions import normalize
            overlay(db,identity,value)
            normalize(value)
        return value

    def list(self,kind,project=None,*,db=None):
        if db is None:
            with self.read() as conn:
                return self.list(kind,project,db=conn)
        query='SELECT id,body,revision FROM objects WHERE kind=?'
        args=[kind]
        if project is not None:
            query+=' AND project=?'
            args.append(project)
        rows=[dict(json.loads(r['body']),id=r['id'],revision=r['revision']) for r in db.execute(query+' ORDER BY updated DESC,id',args)]
        if kind=='thread':
            from memorive.research.workspace.conversation_storage import overlay
            from memorive.research.workspace.answer_versions import normalize
            for row in rows:
                overlay(db,row['id'],row)
                normalize(row)
        return rows

    def recoverable_jobs(self,kind,db):
        complete=db.execute('SELECT complete FROM conversation_migration WHERE id=1').fetchone()['complete']
        if complete:
            ids=[r[0] for r in db.execute("SELECT id FROM conversation_jobs WHERE kind=? AND status IN ('QUEUED','RUNNING')",(kind,))]
        else:
            ids=[r[0] for r in db.execute("SELECT id FROM objects WHERE kind=? AND json_extract(body,'$.status') IN ('QUEUED','RUNNING')",(kind,))]
        return [self.get(kind,identity,db=db) for identity in ids]

    def active_jobs(self,thread_id,project,*,db=None):
        if db is None:
            with self.read() as conn:
                return self.active_jobs(thread_id,project,db=conn)
        complete=db.execute('SELECT complete FROM conversation_migration WHERE id=1').fetchone()['complete']
        if complete:
            ids=[r['id'] for r in db.execute("SELECT id FROM conversation_jobs WHERE kind='job' AND thread_id=? AND project=? AND status IN ('RUNNING','QUEUED')",(thread_id,project))]
        else:
            ids=[r['id'] for r in db.execute("SELECT id FROM objects WHERE kind='job' AND project=? AND json_extract(body,'$.thread_id')=? AND json_extract(body,'$.status') IN ('RUNNING','QUEUED')",(project,thread_id))]
        return [self.get('job',identity,db=db) for identity in ids]

    def put(self,kind,identity,project,value,*,expected=None,db=None):
        if db is None:
            with self.tx() as conn:
                return self.put(kind,identity,project,value,expected=expected,db=conn)
        old=self.get(kind,identity,db=db)
        if expected is not None and (old or {}).get('revision',0)!=expected:
            raise ValueError('REVISION_CONFLICT')
        rev=(old or {}).get('revision',0)+1
        body={k:v for k,v in value.items() if k not in {'id','revision'}}
        serialized=packed(body)
        updated=now()
        db.execute('INSERT INTO objects VALUES(?,?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body,revision=excluded.revision,updated=excluded.updated,project=excluded.project',
            (kind,identity,project,serialized,rev,updated))
        if getattr(db,'forgetting',False):
            db.forgotten[(kind,identity)]=json.loads(serialized)
        if self.files is not None and self.files.keeps(kind,body,db):
            from memorive.platform.records.datafiles import Entry
            db.pending[(kind,identity)]=Entry(kind,identity,project,json.loads(serialized),rev,updated)
        from memorive.research.workspace.conversation_storage import sync,overlay
        sync(db,kind,identity,project,body,rev,len(serialized.encode('utf-8')),new=old is None,clock=self.lifecycle_clock())
        if kind=='thread':
            overlay(db,identity,body)
            db.execute('UPDATE conversation_migration SET nav_epoch=nav_epoch+1 WHERE id=1')
        # The material of a temporary conversation stays in it: no other program hears of it.
        if kind in {'artifact','feedback','connector_document','connector_job','connector_action','job'} and not body.get('temporary_thread'):
            fields=('state','status','content_hash','fingerprint','result')
            before={k:(old or {}).get(k) for k in fields}
            after={k:body.get(k) for k in fields}
            before['job_state']=((old or {}).get('processing') or {}).get('control_state')
            after['job_state']=(body.get('processing') or {}).get('control_state')
            if old is None or before!=after:
                if kind=='job' and body.get('thread_id') and db.execute(
                    "SELECT 1 FROM objects WHERE kind='thread' AND id=? AND json_extract(body,'$.temporary')",
                    (body['thread_id'],)).fetchone():
                    return dict(body,id=identity,revision=rev)
                self.event('MEMO_PUBLIC_'+kind.upper(),identity,{'project':project,'kind':kind,
                    'state':body.get('state') or body.get('status'),'job_state':after['job_state'],'revision':rev},db)
        return dict(body,id=identity,revision=rev)

    def event(self,event,identity,body,db):
        # Never record full chat prompts, credentials or forgotten memory text in audit events.
        db.execute('INSERT INTO events(event,object_id,at,body) VALUES(?,?,?,?)',(event,identity,now(),packed(body)))

    def delete(self,kind,identity,db):
        """Delete one row. A kind kept in files must be deleted here, not by its own DELETE: its files go with it,
        or the next start would bring it back from them."""
        row=db.execute('SELECT project,revision,body FROM objects WHERE kind=? AND id=?',(kind,identity)).fetchone()
        db.execute('DELETE FROM objects WHERE kind=? AND id=?',(kind,identity))
        if getattr(db,'forgetting',False):
            db.forgotten[(kind,identity)]=None
        if row is not None and self.files is not None and self.files.keeps(kind,json.loads(row['body']),db):
            from memorive.platform.records.datafiles import Entry
            db.pending[(kind,identity)]=Entry(kind,identity,row['project'],None,row['revision'],now())

    def forgetting(self,db):
        """Marks a transaction that makes the user's text go (a forgotten memory or conversation): its records
        keep no earlier line in their files, and the database copies kept aside (BACKUP_NAME, damaged ones a
        rebuild moved) get the records as it leaves them, nothing else; a copy that cannot be opened or written
        keeps what it held (_scrub_backups). secure_delete zeroes freed pages here and there, and the WAL is
        emptied after commit, so no old text stays in free space.
        """
        db.forgetting=True
        db.execute('PRAGMA secure_delete=ON')

    def _scrub_backups(self,forgotten):
        """Give the copies kept aside the rows a forgetting transaction changed, as it left them (rows of every kind,
        kept in files or not); a kind may clean its other tables there (scrub_copy)."""
        for path in sorted([self.root/self.BACKUP_NAME,*self.root.glob('research_workspace_v1.damaged-*.sqlite3')]):
            if not path.exists():
                continue
            try:
                copy=sqlite3.connect(path,timeout=15)
                try:
                    copy.execute('PRAGMA secure_delete=ON')
                    for (kind,identity),body in sorted(forgotten.items()):
                        if body is None:
                            copy.execute('DELETE FROM objects WHERE kind=? AND id=?',(kind,identity))
                        else:
                            copy.execute('UPDATE objects SET body=? WHERE kind=? AND id=?',(packed(body),kind,identity))
                        scrub=getattr(self.files.kinds.get(kind),'scrub_copy',None) if self.files is not None else None
                        if scrub is not None:
                            scrub(copy,kind,identity,body)
                    copy.commit()
                    # Earlier versions of the rows that the copy freed long ago are not zeroed there: rewrite it whole.
                    copy.execute('VACUUM')
                    if copy.execute('PRAGMA journal_mode').fetchone()[0]=='wal':
                        copy.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                finally:
                    copy.close()
            except (sqlite3.DatabaseError,OSError) as error:
                # A copy this cannot change keeps what it held. Every start reports one too damaged to open
                # (bring_up_to_files), so the user can delete it; one that opens but cannot be written (read-only, held
                # by another program) is reported only here, in the runtime log.
                try:
                    from memorive.platform.logs import log_error
                    log_error('ResearchStore','遗忘后未能清理留存的数据库副本(副本可能仍有旧内容)',
                              context={'step':'scrub_backups','error':type(error).__name__})
                except Exception:  # a log that cannot be written changes nothing of the forgetting
                    pass

    def _unreadable_copies(self):
        found=[]
        for path in sorted([self.root/self.BACKUP_NAME,*self.root.glob('research_workspace_v1.damaged-*.sqlite3')]):
            if not path.exists():
                continue
            try:
                copy=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=15)
                try:
                    copy.execute('SELECT 1 FROM objects LIMIT 1').fetchall()
                finally:
                    copy.close()
            except (sqlite3.DatabaseError,OSError):
                found.append('COPY_UNREADABLE:'+path.name)
        return found

    # --- kinds kept in files -----------------------------------------------------------------------------

    def _pend_changed_rows(self,db):
        """A record whose watched rows changed in this transaction is written again with them, also where its own
        row did not change; rows that Store.restore put back are as their files have them already."""
        from memorive.platform.records.datafiles import Entry
        for kind,identity in db.execute('SELECT kind,id FROM temp.changed_rows').fetchall():
            key=(kind,identity)
            if key in db.pending or key in db.restored:
                continue
            row=db.execute('SELECT project,body,revision,updated FROM objects WHERE kind=? AND id=?',key).fetchone()
            if row is not None and self.files.keeps(kind,json.loads(row['body']),db):
                db.pending[key]=Entry(kind,identity,row['project'],json.loads(row['body']),row['revision'],row['updated'])
        db.execute('DELETE FROM temp.changed_rows')

    def restore(self,entry,db):
        """Write one record read back from its files as its row: same revision, same time of change; no file is
        written and no event recorded."""
        serialized=packed(dict(entry.body))
        new=db.execute('SELECT 1 FROM objects WHERE kind=? AND id=?',(entry.kind,entry.id)).fetchone() is None
        db.execute('INSERT INTO objects VALUES(?,?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body,revision=excluded.revision,updated=excluded.updated,project=excluded.project',
            (entry.kind,entry.id,entry.project,serialized,entry.revision,entry.updated))
        from memorive.research.workspace.conversation_storage import sync
        sync(db,entry.kind,entry.id,entry.project,dict(entry.body),entry.revision,len(serialized.encode('utf-8')),new=new,clock=self.lifecycle_clock())
        if entry.kind=='thread':
            db.execute('UPDATE conversation_migration SET nav_epoch=nav_epoch+1 WHERE id=1')
        if hasattr(db,'restored'):
            db.restored.add((entry.kind,entry.id))
        restored=getattr(self.files.kinds.get(entry.kind),'restored',None) if self.files is not None else None
        if restored is not None:
            restored(self.files,entry,db)

    def _behind(self,db,scan):
        return rows_behind(self.files,db,scan)

    def _refresh_pages(self,every):
        """Pages made from records (STATE.md of working memory), after records came from the files: every page when
        rows changed or were rebuilt, otherwise only those missing."""
        for kind in self.files.kinds.values():
            refresh=getattr(kind,'refresh',None)
            if refresh is not None:
                refresh(self.files,every)

    BACKUP_NAME='research_workspace_v1.before-files.sqlite3'
    UNFINISHED='unfinished-writes'  # folder next to the database: one note per write of several records under way

    def _note_unfinished(self,entries):
        from memorive.platform.records.lines import write_atomic
        note=self.root/self.UNFINISHED/(uid('write_')+'.json')
        write_atomic(note,packed([{'kind':e.kind,'id':e.id,'project':e.project,'revision':e.revision,'deleted':e.body is None}
                                  for e in entries]).encode('utf-8'),journal=False)
        return note

    def _unfinished(self):
        folder=self.root/self.UNFINISHED
        return sorted(folder.glob('write_*.json')) if folder.is_dir() else []

    def _settle_unfinished(self,db,scan,fresh=False):
        """Settles several-record writes a crash stopped before commit. All files written: taken whole by the
        start's bringing up. Otherwise undone whole, each record back to the version before: the database
        row, else the kind's earlier version (FileKind.before); with neither, the write made it and its file
        goes. fresh: a new database, so a missing row says nothing and a kind without before() cannot be
        undone. Returns the undone records (the start leaves them alone), notes to remove, problems, and held
        (a note unreadable: which records are half written is unknown, so no file may override its row). A
        write that cannot be undone keeps its note, its records left alone until it can.
        """
        from memorive.platform.records.datafiles import Entry
        undone,notes,problems,held=set(),[],[],False
        for note in self._unfinished():
            try:
                items=json.loads(note.read_text(encoding='utf-8'))
            except ValueError:
                # Notes are written whole before any file of their write: a note that does not parse held no write.
                notes.append(note)
                continue
            except OSError:
                problems.append(f'UNFINISHED_WRITE_NOT_READ:{note.name}')  # held by another program: next start
                held=True
                continue
            def written(item):
                key=(item['kind'],item['id'])
                if item['deleted']:
                    return scan.deleted.get(key,0)>=item['revision'] or key not in scan.entries
                return key in scan.entries and scan.entries[key][0].revision>=item['revision']
            if all(written(item) for item in items):
                notes.append(note)
                continue
            back,earlier,keys=[],[],[]
            for item in items:
                key=(item['kind'],item['id'])
                keys.append(key)
                row=db.execute('SELECT project,body,revision,updated FROM objects WHERE kind=? AND id=?',key).fetchone()
                before=getattr(self.files.kinds.get(key[0]),'before',None)
                if row is not None:
                    # The database is the version from before the write, also where the user changed the record
                    # again on a start that could not read this note.
                    back.append(Entry(key[0],key[1],row['project'],json.loads(row['body']),row['revision'],row['updated']))
                elif before is not None:
                    entry=before(self.files,key[1],item['project'],item['revision'])
                    if entry is not None and entry.body is not None:
                        back.append(entry)
                        earlier.append(entry)
                    elif key in scan.entries:
                        back.append(Entry(key[0],key[1],scan.entries[key][0].project,None,scan.entries[key][0].revision,now()))
                elif fresh:
                    back=None  # no version from before the write to put back
                    break
                elif key in scan.entries:
                    entry=scan.entries[key][0]
                    back.append(Entry(key[0],key[1],entry.project,None,entry.revision,now()))
            if back is None:
                # Its records are taken as the files have them, and the note stays for the next start.
                problems.append(f'UNFINISHED_WRITE_NOT_UNDONE:{note.name}:NO_EARLIER_VERSION')
                continue
            undone.update(keys)
            # Written here, not with the commit: a kind that cannot undo its part must not keep the workspace shut.
            try:
                self.files.write_files(back,db)
                notes.append(note)
            except Exception as exc:
                problems.append(f'UNFINISHED_WRITE_NOT_UNDONE:{note.name}:{type(exc).__name__}')
            # The earlier versions go into the database too, also when their files could not be put back: the
            # database then holds the version from before the write, and the note undoes the files next time.
            for entry in earlier:
                self.restore(entry,db)
        return undone,notes,problems,held

    def bring_up_to_files(self):
        """At start: brings rows up to newer files (a write stopped between the two); writes files for rows that
        have none or an older one (the first start after an update exports them with the same ids and
        revisions, so twice gives one record); rebuilds the catalog and reports. Before the first export the
        database is copied once to BACKUP_NAME, never written again. A row is deleted only when the files say
        so (a deletion at its revision or later, or the file the catalog lists at its revision is gone); an
        unreadable file deletes nothing, and while any is unreadable no row is deleted, only reported.
        """
        if self.files is None:
            return None
        listed=self.files.catalog.revisions()
        with self.read() as db:
            _revisions,behind=self._behind(db,self.files.scan())
        backup=self.root/self.BACKUP_NAME
        if behind and not backup.exists():
            # The backup is made without free pages (VACUUM INTO), and the database itself is vacuumed once: what
            # earlier versions freed before pages were zeroed on every write is gone from both.
            partial=backup.with_name(backup.name+'.partial')
            if partial.exists():
                partial.unlink()
            source=sqlite3.connect(self.path,timeout=15,isolation_level=None)
            try:
                source.execute('VACUUM INTO ?',(str(partial),))
                os.replace(partial,backup)
                source.execute('VACUUM')
                source.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            finally:
                source.close()
        restored=0
        removed,unread=[],[]
        with self.tx() as db:
            # Read inside the transaction: no other writer can write a file while this one holds the database.
            scan=self.files.scan()
            undone,notes,settling,held=self._settle_unfinished(db,scan)
            revisions,behind=self._behind(db,scan)
            behind=[item for item in behind if tuple(item.split(':',1)) not in undone]
            for key,(entry,_path) in scan.entries.items():
                if key in undone or held:
                    # held: any file newer than its row may be half of the write whose note could not be read.
                    # Rows ahead of their files are still exported below: the half write is never among them.
                    continue
                ahead=getattr(self.files.kinds.get(key[0]),'ahead',None)
                if revisions.get(key,0)<entry.revision or (ahead is not None and ahead(self.files,entry,db)):
                    self.restore(entry,db)
                    restored+=1
            for key,revision in sorted(revisions.items()):
                if key in scan.entries or key in undone:
                    continue
                listed_revision,path=listed.get(key,(0,None))
                gone=(not scan.problems and listed_revision>=revision and path is not None
                      and not windows_io_path(self.files.root/path).exists())
                item=f'{key[0]}:{key[1]}'
                if not held and (scan.deleted.get(key,0)>=revision or gone):
                    db.execute('DELETE FROM objects WHERE kind=? AND id=?',key)
                    if item in behind:
                        behind.remove(item)
                    removed.append(item)
                elif path is not None and windows_io_path(self.files.root/path).exists() and item in behind:
                    # Its file is there but was not read (damaged, or held by another program): left as it is,
                    # neither overwritten from the row nor taken as deleted.
                    behind.remove(item)
                    unread.append(item)
            from memorive.platform.records.datafiles import Entry
            # Projects first: the folder of a project is named after it, and other kinds write into that folder.
            for item in sorted(behind,key=lambda item:(not item.startswith('project:'),item)):
                kind,identity=item.split(':',1)
                row=db.execute('SELECT project,body,revision,updated FROM objects WHERE kind=? AND id=?',(kind,identity)).fetchone()
                db.pending[(kind,identity)]=Entry(kind,identity,row['project'],json.loads(row['body']),row['revision'],row['updated'])
        late=self.files.problems_since(scan)  # what the kinds found while their records were restored
        for note in notes:
            note.unlink(missing_ok=True)  # a start may have settled it already
        self.files.rebuild_catalog(self.files.scan())
        self._refresh_pages(every=bool(restored or behind or removed or undone or self._start_undone))
        # A copy kept aside that cannot be opened cannot have forgotten text taken out of it: the user is told.
        return {'restored':restored,'exported':behind,'removed':removed,'unread':unread,'undone':sorted(f'{k}:{i}' for k,i in undone|self._start_undone),
                'duplicates':scan.duplicates,'problems':self._start_problems+scan.problems+late+settling+self._unreadable_copies()}

    def rebuild_from_files(self):
        """Make the rows of every kind kept in files again from the files alone, and the catalog. Refused while
        a row holds more than its files (REBUILD_FILES_BEHIND): rebuilding then would lose it."""
        if self._unfinished():
            raise ValueError('REBUILD_UNFINISHED_WRITE')  # bring_up_to_files settles it first (rebuild.run does)
        with self.tx() as db:
            scan=self.files.scan()
            _revisions,behind=self._behind(db,scan)
            if behind:
                raise ValueError('REBUILD_FILES_BEHIND:'+' '.join(behind[:20]))
            for kind,identity in _revisions:  # the rows kept in files; material of a temporary conversation stays
                db.execute('DELETE FROM objects WHERE kind=? AND id=?',(kind,identity))
            for entry,_path in scan.entries.values():
                self.restore(entry,db)
        counts={}
        for kind,_identity in scan.entries:
            counts[kind]=counts.get(kind,0)+1
        problems=list(scan.problems)+self.files.problems_since(scan)
        try:
            self.files.rebuild_catalog(scan)
        except (OSError,sqlite3.Error) as error:
            # The rows are made again already; the catalog follows at the next start (bring_up_to_files), and the
            # rebuild is not noted as done.
            problems.append(f'CATALOG_NOT_WRITTEN:{type(error).__name__}')
        else:
            self.files.note_build(now(),counts)
        self._refresh_pages(every=True)
        return {'records':counts,'duplicates':scan.duplicates,'problems':problems,'covers':sorted(self.files.kinds)}

    def snapshot(self,kinds):
        marks=','.join('?'*len(kinds))
        with self.read() as db:
            return [tuple(r) for r in db.execute(f'SELECT kind,id,project,revision,updated,body FROM objects WHERE kind IN ({marks}) ORDER BY kind,id',list(kinds))]
