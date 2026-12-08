"""What the host of an access found when it last loaded Memorive, for that Agent's dot on Settings › Agent Access.

An Agent's host (Codex, Claude Code, …) starts Memorive's MCP server with the access's id (developer_protocol.py,
agent_entry.py --client). Once the host has finished the handshake, and again at its calls, the server asks what the
access may do, as the host would (memo.capabilities), and opens the source of one excerpt the access may read
(memo.read_evidence); it keeps what it found as the access's receipt. agent_connect.py reads the receipts for the table
of Agents: an access switched on and not loaded by a host since waits, else it shows what the host found. The receipts
are in the database only (one record per access, kind developer_receipt; DATA_FILES.md: the state of running work),
and go with their access.
"""
import contextlib,heapq,json,sqlite3
from memorive.research.workspace import private_notes
from memorive.research.workspace.store import now

KIND='developer_receipt'
# Excerpts that do not open, the newest papers first, before an access with material is said to open none.
TRIES=5
# What opening an excerpt answers when it is one this access may not see (a temporary conversation's, or the reader's
# own Zotero notes not given to it): another is tried, and it is not counted as a try.
NOT_ITS_OWN=frozenset({'EVIDENCE_NOT_FOUND','PRIVATE_NOTES_REVOKED'})


def samples(db,client,projects):
    """(excerpt id, project): the first excerpt of each paper of these projects, the papers changed last first, read one
    paper at a time, so that a check that opens one reads no further; without the reader's own Zotero notes and
    highlights the access is not given (private_notes)."""
    given={g['connection_id'] for g in client.get('private_notes') or [] if g['read']}
    own=lambda binding:private_notes.connection_of({'source_binding':json.loads(binding) if binding else None})
    papers=[db.execute("""SELECT updated,id,json_extract(body,'$.source_binding') FROM objects WHERE kind='artifact' AND project=?
        AND json_extract(body,'$.state')='active' AND json_extract(body,'$.temporary_thread') IS NULL ORDER BY updated DESC""",(project,))
        for project in projects]
    tagged=lambda rows,project:((updated,artifact,binding,project) for updated,artifact,binding in rows)
    try:
        for _,artifact,binding,project in heapq.merge(*map(tagged,papers,projects),key=lambda paper:paper[0],reverse=True):
            if own(binding) not in given|{None}:
                continue
            first=db.execute('SELECT id FROM chunks WHERE project=? AND artifact_id=? ORDER BY rowid LIMIT 1',(project,artifact)).fetchone()
            if first:
                yield first[0],project
    finally:
        for rows in papers:
            rows.close()


def check(api,client):
    """(reach, error) of an access, asked through the access as its host asks: evidence (the source of an excerpt it may
    read opened), empty (its projects hold nothing it may read), denied (it may not read) or failed (TRIES excerpts did
    not open, and none did; error: why the last did not). An excerpt whose file cannot be read now (moved, a drive
    offline) is one that did not open."""
    able=api.call(client['id'],'memo.capabilities')
    if 'read' not in able['scopes']:
        return 'denied',None
    tried,error=0,None
    with api.store.read() as db,contextlib.closing(samples(db,client,[p['id'] for p in able['visible']['projects']])) as found:
        for evidence,project in found:
            try:
                api.call(client['id'],'memo.read_evidence',{'evidence_id':evidence,'project':project})
                return 'evidence',None
            except (ValueError,OSError) as e:
                if isinstance(e,ValueError) and str(e) in NOT_ITS_OWN:
                    continue
                tried,error=tried+1,str(e)[:120]
            if tried>=TRIES:
                break
    return ('failed',error) if error else ('empty',None)


def record(api,client_id,host):
    """Check an access for its host (host: the name and version the host gave) and keep what was found; the reach, or
    None for an access switched off or deleted (the host's tools say so). The host's work goes on when the check or
    the database fails: an error is kept as the reach failed, and a receipt that cannot be read or written now is
    written at the next check."""
    try:
        client=api.store.get('developer_client',client_id)
        if not client or not client['enabled']:
            return None
        try:
            reach,error=check(api,client)
        except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as e:
            reach,error='failed',str(e)[:120]
        api.store.put(KIND,client_id,'',{'on_since':client.get('on_since'),'host':host,'at':now(),'reach':reach,
            **({'error':error} if error else {})})
    except (OSError,sqlite3.Error):
        return None
    return reach


def reach(client,receipt):
    """The dot of an access that is on: waiting until a host has loaded Memorive with it since it was switched on
    (on_since, developer_api.py), then what that host found, with the host's name and when."""
    if not receipt or receipt.get('on_since')!=client.get('on_since'):
        return {'state':'waiting'}
    return {'state':receipt['reach'],'host':receipt.get('host') or {},'at':receipt['at'],**({'error':receipt['error']} if 'error' in receipt else {})}
