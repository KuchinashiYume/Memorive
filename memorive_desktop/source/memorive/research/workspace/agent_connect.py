"""One-click access of the Agents on this computer, for the settings page's normal mode (window only).

An Agent counts as installed when its program is on PATH. Connecting turns on an access for it (a new one reads
every project; one it already has is turned on as it was set) and has the Agent's own command add Memorive to its
MCP servers; disconnecting turns the access off and has the Agent remove it. Memorive never writes an Agent's
configuration files. DeepSeek Harness has no command for this: its access is turned on here, and the user pastes
the entry the row gives into the Harness's MCP settings.
"""
import os,subprocess,threading
from pathlib import Path
from memorive.models.cli.windows import native_process_path,template_command
from memorive.research.workspace.agent_forms import AGENTS,forms
from memorive.research.workspace.developer_api import ACCESS_PRESETS,ALL_PROJECTS,CLIENT_FIELDS

METHODS=frozenset({'memo.agent_connections','memo.agent_connect','memo.agent_disconnect'})
SERVER='memorive'
NAMES={'codex':'Codex','claude-code':'Claude Code','deepseek-harness':'DeepSeek Harness'}
PROGRAMS={'codex':'codex','claude-code':'claude','deepseek-harness':'dsh'}
# The Agents' own commands, as the help of the installed programs gives them (2026-12-07: Codex `mcp add <NAME> --
# <COMMAND>...`, Claude Code `mcp add -s, --scope <scope> <name> <command> [args...]`). The user scope of Claude
# Code holds it for every folder, as the access holds every project. DeepSeek Harness 44.7 has no such command.
ADD={'codex':['mcp','add',SERVER,'--'],'claude-code':['mcp','add','--scope','user',SERVER,'--']}
REMOVE={'codex':['mcp','remove',SERVER],'claude-code':['mcp','remove','--scope','user',SERVER]}
READ=next(p['scopes'] for p in ACCESS_PRESETS if p['id']=='read')
TIMEOUT=60
# What cmd.exe would read in a wrapper's arguments other than as text: such a wrapper is not run.
CMD_SPECIAL=frozenset('"%!^&|<>\r\n')
_busy=threading.Lock()


def find(agent):
    """The Agent's program in the folders of PATH, in their order; None when it is in none of them."""
    names=[PROGRAMS[agent]+e for e in ('.exe','.cmd','.bat')] if os.name=='nt' else [PROGRAMS[agent]]
    for folder in os.environ.get('PATH','').split(os.pathsep):
        folder=folder.strip().strip('"')
        if folder and Path(folder).is_absolute():
            for name in names:
                if (Path(folder)/name).is_file():
                    return Path(folder)/name
    return None


def command_line(program,arguments):
    """How the program is started with these arguments and no shell reading them: a program as it is, an npm
    wrapper through Node; another wrapper through cmd.exe, only when nothing in the line is special to cmd."""
    if program.suffix.lower() not in {'.cmd','.bat'}:
        return [native_process_path(program),*arguments]
    try:
        return template_command(str(program),arguments)
    except ValueError:
        pass
    if any(CMD_SPECIAL&set(a) for a in (str(program),*arguments)):
        raise ValueError('AGENT_COMMAND_UNSAFE')
    shell=Path(os.environ.get('SystemRoot') or r'C:\Windows')/'System32'/'cmd.exe'
    return f'"{shell}" /d /s /c "{subprocess.list2cmdline([str(program),*arguments])}"'


def run(program,arguments):
    """(True, '') when the command did its work, else (False, the first line it wrote of why)."""
    try:
        done=subprocess.run(command_line(program,arguments),capture_output=True,stdin=subprocess.DEVNULL,timeout=TIMEOUT,
            text=True,encoding='utf-8',errors='replace',shell=False,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:
        return False,f'no answer in {TIMEOUT} s'
    except OSError as e:
        return False,str(e)[:200]
    if done.returncode==0:
        return True,''
    lines=[l.strip() for l in (done.stderr+'\n'+done.stdout).splitlines() if l.strip()]
    return False,(lines[0] if lines else f'exit code {done.returncode}')[:200]


class AgentConnect:
    def __init__(self,ws):
        self.ws=ws;self.store=ws.store;self.developer=ws.developer

    def call(self,method,p):
        if method=='memo.agent_connections':
            if p:
                raise ValueError('API_ARGUMENTS_INVALID')
            return {'agents':[self.row(a) for a in AGENTS]}
        if set(p)!={'agent'} or p['agent'] not in AGENTS:
            raise ValueError('API_ARGUMENTS_INVALID')
        with _busy:
            return (self.connect if method=='memo.agent_connect' else self.disconnect)(p['agent'])

    def client(self,agent):
        """The access the Agent was connected with, else the first one that names it (one row per Agent)."""
        link=self.store.get('agent_link',agent) or {}
        found=self.store.get('developer_client',link['client_id']) if link.get('client_id') else None
        return found or next((c for c in self.store.list('developer_client') if c.get('agent')==agent),None)

    def row(self,agent):
        """state: missing (not on PATH), ready or connected; error and detail: why the last connect or disconnect
        did not finish. manual: the entry for DeepSeek Harness's settings, while it is connected."""
        link,c=self.store.get('agent_link',agent) or {},self.client(agent)
        connected=bool(link.get('connected') and c and c['id']==link.get('client_id') and c['enabled'])
        row={'agent':agent,'name':NAMES[agent],'state':'connected' if connected else 'ready' if find(agent) else 'missing',
             'client_id':c['id'] if c else None,'error':link.get('error'),'detail':link.get('detail','')}
        if agent not in ADD:
            row['manual']=forms(self.developer.config(c['id'])['command']+['--mcp'])[agent] if connected else None
        return row

    def turn(self,c,enabled):
        return self.developer.save(dict({k:c.get(k,'') for k in CLIENT_FIELDS},enabled=enabled),c['id'],c['revision'])

    def link(self,agent,c,connected,error=None,detail=''):
        self.store.put('agent_link',agent,'',{'client_id':c['id'] if c else None,'connected':connected,'error':error,'detail':detail})
        return self.row(agent)

    def connect(self,agent):
        program=find(agent)
        if program is None:
            return self.link(agent,self.client(agent),False,'AGENT_NOT_INSTALLED')
        old=self.client(agent)
        c=self.turn(old,True) if old else self.developer.save({'name':NAMES[agent],'enabled':True,'agent':agent,
            'projects':list(ALL_PROJECTS),'connection_ids':[],'scopes':list(READ)})
        if agent in ADD:
            command=self.developer.config(c['id'])['command']+['--mcp']
            try:
                # An entry of an earlier connection, or one the user wrote, would make the Agent refuse the new one.
                run(program,REMOVE[agent])
                done,detail=run(program,ADD[agent]+command)
            except ValueError as e:
                done,detail,code=False,'',str(e)
            else:
                code='AGENT_COMMAND_FAILED'
            if not done:
                return self.link(agent,c if old and old['enabled'] else self.turn(c,False),False,code,detail)
        return self.link(agent,c,True)

    def disconnect(self,agent):
        c=self.client(agent)
        if c and c['enabled']:
            c=self.turn(c,False)
        if agent not in REMOVE:
            return self.link(agent,c,False)
        program=find(agent)
        if program is None:
            return self.link(agent,c,False,'AGENT_NOT_INSTALLED')
        try:
            done,detail=run(program,REMOVE[agent])
        except ValueError as e:
            return self.link(agent,c,False,str(e))
        return self.link(agent,c,False,None if done else 'AGENT_COMMAND_FAILED',detail)
