"""Integrated stdio entry for source Python and Memorive.exe --memo-agent.

--agent-connect / --agent-disconnect switch an Agent's access on or off as its switch on Settings › Agent Access does
(agent_connect.py); --agent-detect lists that table. An Agent runs them when the user tells it to connect itself to
Memorive (integrations/developer/MEMORIVE_AGENT.md, "Connecting to Memorive").
"""
import argparse,json,re,sqlite3,sys
from pathlib import Path

def main(*, own_profile=None):
    for stream in (sys.stdin,sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    if getattr(sys,'frozen',False):
        source=Path(sys.executable).parent/'_internal/source'
    else:
        source=Path(__file__).resolve().parents[3]
    if str(source) not in sys.path:
        sys.path.insert(0,str(source))
    from memorive.research.workspace.service import ResearchWorkspace, preference_readers
    from memorive.research.workspace.agent_protocol import serve,validate_arguments
    from memorive.research.workspace.skill_install import AGENTS,APPS
    parser=argparse.ArgumentParser(description='Memorive research tools: read evidence and propose drafts')
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--client',help='Desktop-approved local client id; selects API v1 permissions')
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--mcp',action='store_true')
    mode.add_argument('--call')
    mode.add_argument('--connector-call')
    mode.add_argument('--connector-serve',action='store_true',help='answer connector calls, one per line, until none comes for a while')
    agents=[a['id'] for a in (*AGENTS,*APPS)]
    mode.add_argument('--agent-detect',action='store_true',help='list the Agents on this computer and which are switched on')
    mode.add_argument('--agent-connect',choices=agents,metavar='AGENT',help='switch this Agent on: '+', '.join(agents))
    mode.add_argument('--agent-disconnect',choices=agents,metavar='AGENT',help='switch this Agent off')
    mode.add_argument('--setup-card-cli',action='store_true',help='use the local Codex login for an unassigned card writer')
    args=parser.parse_args()
    if args.setup_card_cli:
        if args.client:
            raise ValueError('DESKTOP_ONLY')
        from memorive.research.workspace.headless_models import desktop_profile
        from memorive.desktop.service.service_main import build_settings_controller
        from memorive.desktop.settings.first_card import announce, setup
        profile=own_profile() if own_profile else desktop_profile(args.workspace)
        if profile is None:
            raise ValueError('MEMO_WORKSPACE_NOT_INITIALIZED')
        result=setup(build_settings_controller(profile))
        # The Agent has its answer first: the settings are saved whether or not the message can be written.
        print(json.dumps(result,ensure_ascii=False),flush=True)
        if result['status']=='configured':
            announce(profile.parent,result)
        return 1 if result['status']=='unavailable' else 0
    # A misspelled workspace must not silently create an empty alternate knowledge base.
    if not (args.workspace/'research_workspace_v1.sqlite3').is_file():
        raise ValueError('MEMO_WORKSPACE_NOT_INITIALIZED')
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if hasattr(sys.stdin,'reconfigure'):
        sys.stdin.reconfigure(encoding='utf-8')
    from memorive.research.workspace.headless_models import bind, settings_for
    profile,service=settings_for(args.workspace)
    ws=ResearchWorkspace(args.workspace, **(preference_readers(service) if service else {}))
    try:
        bind(ws,settings=(profile,service))
        switched=args.agent_connect or args.agent_disconnect
        if args.agent_detect or switched:
            # The settings page's own calls, so the page shows each switch as it is left here.
            method='memo.agent_detect' if args.agent_detect else 'memo.agent_connect' if args.agent_connect else 'memo.agent_disconnect'
            print(json.dumps(ws.call(method,{'id':switched} if switched else {},desktop=True),ensure_ascii=False))
            return 0
        if args.client and (args.connector_call or args.connector_serve):
            raise ValueError('SCOPED_CLIENT_USES_API_CALL')
        if args.connector_serve:
            from memorive.research.workspace import companion
            companion.serve(ws.connections,sys.stdin,sys.stdout,error_code)
            return 0
        if args.mcp and args.client:
            from memorive.research.workspace.developer_protocol import serve as scoped_serve
            scoped_serve(ws,args.client)
        elif args.mcp:
            serve(ws)
        else:
            maximum=8*1024*1024 if args.connector_call else 1024*1024
            raw=sys.stdin.read(maximum+1)
            if len(raw)>maximum:
                raise ValueError('TOOL_MESSAGE_TOO_LARGE')
            params=json.loads(raw or '{}')
            if not isinstance(params,dict):
                raise ValueError('TOOL_ARGUMENTS_INVALID')
            if args.client:
                result=ws.developer.call(args.client,args.call,params)
                print(json.dumps(result,ensure_ascii=False))
                return 0
            result=ws.connections.companion(args.connector_call,params) if args.connector_call else ws.call(args.call,validate_arguments(args.call,params))
            print(json.dumps(result,ensure_ascii=False))
    finally:
        ws.close()
    return 0

def _write_error(code):
    # A disconnected caller must not turn an error response into a GUI crash.
    if sys.stderr is not None:
        try:
            print(code,file=sys.stderr,flush=True)
        except (OSError,ValueError):
            pass

def error_code(exc):
    """What a caller is told of an error: a code, never a message that may hold a path or a text."""
    if isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError):
        message=str(exc)
        if re.fullmatch(r'[A-Z][A-Z0-9_]{1,95}',message):
            return message
        if message.startswith('CLIENT_SCOPE_DENIED:'):
            from memorive.research.workspace.developer_api import SCOPES
            if message.split(':',1)[1] in SCOPES:
                return message
    return 'MEMO_IO_ERROR' if isinstance(exc,(OSError,RuntimeError,sqlite3.Error)) else 'TOOL_ARGUMENTS_INVALID'

def entrypoint(run=None):
    """Shared process boundary for source scripts and the windowed EXE."""
    try:
        return (run or main)()
    except (ValueError,KeyError,TypeError,OSError) as exc:
        _write_error(error_code(exc))
        return 2
    except KeyboardInterrupt:
        _write_error('MEMO_AGENT_INTERRUPTED')
        return 130
    except Exception:
        _write_error('MEMO_AGENT_INTERNAL_ERROR')
        return 1

if __name__=='__main__':
    raise SystemExit(entrypoint())
