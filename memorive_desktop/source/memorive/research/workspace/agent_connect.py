"""The Agents on this computer and their accesses, for the settings page's normal mode (window only): a table of
one row per Agent, each with a switch.

An Agent of skill_install.AGENTS is found when one of its programs is on PATH or one of its home folders is there; it
has a row while it is found or has an access. Switching a row on turns on its access (a new one reads every project;
one it already has is turned on as it was set). Codex, Claude Code and Antigravity are then told by their own command
to add Memorive to their MCP servers; any other Agent, and these when the program of the command is not on PATH, get
the entry the row gives, for the user to copy. Switching off turns the access off and has those remove the entry. An Agent
found nowhere is added by its name alone; its access is its row. Memorive never writes an Agent's configuration.
"""
import json,os,subprocess,threading
from pathlib import Path
from memorive.models.cli.windows import native_process_path,template_command
from memorive.research.workspace.agent_forms import forms
from memorive.research.workspace.developer_api import ACCESS_PRESETS,ALL_PROJECTS,CLIENT_FIELDS
from memorive.research.workspace.skill_install import AGENTS,present

METHODS=frozenset({'memo.agent_detect','memo.agent_connect','memo.agent_disconnect','memo.agent_add'})
SERVER='memorive'
KNOWN={a['id']:a for a in AGENTS}
# The programs each Agent puts on PATH (Cursor and Antigravity: the CLI, then the editor's launcher).
PROGRAMS={'claude-code':('claude',),'codex':('codex',),'cursor':('cursor-agent','cursor'),'antigravity':('agy','antigravity'),
          'github-copilot':('copilot',),'opencode':('opencode',),'deepseek-harness':('dsh',),'codebuddy':('codebuddy',)}
# The Agents' own commands, as the help of the installed programs gives them (2026-12-07: Codex `mcp add <NAME> --
# <COMMAND>...`, Claude Code `mcp add -s, --scope <scope> <name> <command> [args...]`; the forms of agent_forms.py,
# checked 2026-11-25; Antigravity `agy mcp add [flags] <name> <commandOrUrl> [args...]` into ~/.gemini/config/mcp_config.json,
# which its App, IDE and CLI read, antigravity.google/docs/mcp, checked 2026-12-07). The user scope of Claude Code holds
# it in every folder, as the access holds every project. DeepSeek Harness 44.7 has no such command (its MCP servers are
# set in its settings or a patch file). RUNS: the program that takes the command.
RUNS={'codex':('codex',),'claude-code':('claude',),'antigravity':('agy',)}
ADD={'codex':['mcp','add',SERVER,'--'],'claude-code':['mcp','add','--scope','user',SERVER,'--'],'antigravity':['mcp','add',SERVER,'--']}
REMOVE={'codex':['mcp','remove',SERVER],'claude-code':['mcp','remove','--scope','user',SERVER],'antigravity':['mcp','remove',SERVER]}
READ=next(p['scopes'] for p in ACCESS_PRESETS if p['id']=='read')
TIMEOUT=60
# What cmd.exe would read in a wrapper's arguments other than as text: such a wrapper is not run.
CMD_SPECIAL=frozenset('"%!^&|<>\r\n')
_busy=threading.Lock()


def home():
    return Path.home()


def find(programs):
    """The first of these programs in the folders of PATH, in their order; None when none is there."""
    names=[p+e for p in programs for e in ('.exe','.cmd','.bat')] if os.name=='nt' else list(programs)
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


def form(command,agent):
    """What the user copies into an Agent: the form agent_forms gives for it, else the mcpServers entry most
    Agents read (where it goes is the Agent's to say)."""
    return forms(command).get(agent) or {'format':'json','file':None,
        'text':json.dumps({'mcpServers':{SERVER:{'command':command[0],'args':command[1:]}}},ensure_ascii=False,indent=2)+'\n'}


class AgentConnect:
    def __init__(self,ws):
        self.ws=ws;self.store=ws.store;self.developer=ws.developer

    def call(self,method,p):
        if method=='memo.agent_detect':
            if p:
                raise ValueError('API_ARGUMENTS_INVALID')
            return {'agents':self.rows()}
        key='name' if method=='memo.agent_add' else 'id'
        if set(p)!={key} or not isinstance(p[key],str):
            raise ValueError('API_ARGUMENTS_INVALID')
        with _busy:
            return {'memo.agent_add':self.add,'memo.agent_connect':self.connect,'memo.agent_disconnect':self.disconnect}[method](p[key])

    def found(self,agent):
        return find(PROGRAMS[agent]) is not None or present(home(),KNOWN[agent])

    def mine(self,identity,clients=None):
        """The accesses of a row: of an Agent of KNOWN, those that name it, the ones on first; else the access of
        that id that names no Agent."""
        clients=self.store.list('developer_client') if clients is None else clients
        if identity in KNOWN:
            return sorted((c for c in clients if c.get('agent')==identity),key=lambda c:not c['enabled'])
        return [c for c in clients if c['id']==identity and not c.get('agent')]

    def row(self,identity,error=None,detail='',clients=None):
        """id: the Agent's id, or for one added by name the id of its access (agent ''). found: its program or home
        folder is here. command: switching it on and off runs its own command. form: what to copy, while it is on
        and has no command. error and detail: why the switch did not finish."""
        known,c=KNOWN.get(identity),next(iter(self.mine(identity,clients)),None)
        command=identity in RUNS and find(RUNS[identity]) is not None
        on=bool(c and c['enabled'])
        return {'id':identity,'name':known['name'] if known else c['name'],'agent':identity if known else '',
                'client_id':c['id'] if c else None,'found':bool(known) and self.found(identity),'command':command,
                'connected':on,'form':form(self.developer.config(c['id'])['command']+['--mcp'],identity) if on and not command else None,
                'error':error,'detail':detail}

    def rows(self):
        clients=self.store.list('developer_client')
        named=sorted((c for c in clients if not c.get('agent')),key=lambda c:c['name'].casefold())
        return [self.row(a,clients=clients) for a in KNOWN if self.mine(a,clients) or self.found(a)]+[self.row(c['id'],clients=clients) for c in named]

    def turn(self,c,enabled):
        return self.developer.save(dict({k:c.get(k,'') for k in CLIENT_FIELDS},enabled=enabled),c['id'],c['revision'])

    def connect(self,identity):
        mine=self.mine(identity)
        if identity not in KNOWN and not mine:
            raise ValueError('AGENT_NOT_FOUND')
        before=mine[0] if mine else None
        c=before if before and before['enabled'] else self.turn(before,True) if before else self.developer.save({
            'name':KNOWN[identity]['name'],'enabled':True,'agent':identity,'projects':list(ALL_PROJECTS),'connection_ids':[],'scopes':list(READ)})
        program=find(RUNS[identity]) if identity in RUNS else None
        if program is None:
            return self.row(identity)
        try:
            # An entry of an earlier connection, or one the user wrote, would make the Agent refuse the new one.
            run(program,REMOVE[identity])
            done,detail=run(program,ADD[identity]+self.developer.config(c['id'])['command']+['--mcp'])
        except ValueError as e:
            done,detail,code=False,'',str(e)
        else:
            code='AGENT_COMMAND_FAILED'
        if done:
            return self.row(identity)
        if not (before and before['enabled']):
            self.turn(c,False)
        return self.row(identity,code,detail)

    def disconnect(self,identity):
        mine=self.mine(identity)
        if identity not in KNOWN and not mine:
            raise ValueError('AGENT_NOT_FOUND')
        for c in mine:
            if c['enabled']:
                self.turn(c,False)
        program=find(RUNS[identity]) if identity in RUNS else None
        if program is None:
            return self.row(identity)
        try:
            done,detail=run(program,REMOVE[identity])
        except ValueError as e:
            return self.row(identity,str(e))
        return self.row(identity,None if done else 'AGENT_COMMAND_FAILED',detail)

    def add(self,name):
        """An Agent by its name: one of KNOWN (its name or id) is switched on as its row is; an access of that name
        is turned on; else a new access of that name is made, switched on."""
        key=name.strip().casefold()
        agent=next((a['id'] for a in AGENTS if key in {a['id'],a['name'].casefold()}),None)
        same=next((c for c in self.store.list('developer_client') if not c.get('agent') and c['name'].strip().casefold()==key),None)
        if agent or same:
            return self.connect(agent or same['id'])
        c=self.developer.save({'name':name,'enabled':True,'agent':'','projects':list(ALL_PROJECTS),'connection_ids':[],'scopes':list(READ)})
        return self.row(c['id'])
