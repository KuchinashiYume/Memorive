"""The Agents on this computer and their accesses, for the settings page's normal mode (window only): a table of
one row per Agent, each with a switch, and the Agents switched on (for the research page's hand-off).

An Agent of skill_install.AGENTS is found when one of its programs is on PATH or one of its home folders is there; it
has a row while it is found or has an access. Switching a row on turns on its access (a new one reads every project;
one it already has is turned on as it was set), adds Memorive to the Agent's MCP servers and installs the memo-research
Skill for it; switching off turns the access off, takes that entry out and moves the Skill to the backups. The entry is
added by the Agent's own command when its program is on PATH (RUNS), else written into its config file (CONFIGS: the
file as it was is copied to the backups first, and only Memorive's entry is ever written or taken out); an Agent with
neither gets the entry on its row, for the user to copy. An Agent found nowhere is added by its name alone; its access
is its row (no entry and no Skill: where they go is that Agent's to say).
"""
import json,os,subprocess,threading
from pathlib import Path
from memorive.models.cli.windows import native_process_path,template_command
from memorive.research.workspace.agent_forms import forms
from memorive.research.workspace.developer_api import ACCESS_PRESETS,ALL_PROJECTS,CLIENT_FIELDS,developer_folder
from memorive.research.workspace.skill_install import AGENTS,SKILL,SkillTargets,backup_folder,present,state,tree_hash

METHODS=frozenset({'memo.agent_detect','memo.agent_connect','memo.agent_disconnect','memo.agent_add','memo.agent_connected'})
SERVER='memorive'
KNOWN={a['id']:a for a in AGENTS}
# The programs each Agent puts on PATH (Grok Build and Antigravity: the CLI, then the editor's launcher).
PROGRAMS={'claude-code':('claude',),'codex':('codex',),'cursor':('cursor-agent','cursor'),'antigravity':('agy','antigravity'),
          'github-copilot':('copilot',),'opencode':('opencode',),'deepseek-harness':('dsh',),'codebuddy':('codebuddy',)}
# The Agents' own commands, as the help of the installed programs or their documentation gives them: Codex `mcp add
# <NAME> -- <COMMAND>...` and Claude Code `mcp add -s, --scope <scope> <name> <command> [args...]` (2026-12-07, the forms of
# agent_forms.py checked 2026-11-25); Antigravity `agy mcp add [flags] <name> <commandOrUrl> [args...]` into
# ~/.gemini/config/mcp_config.json, which its App, IDE and CLI read (antigravity.google/docs/mcp); GitHub Copilot CLI
# `copilot mcp add SERVER-NAME -- COMMAND [ARGS...]` into ~/.copilot/mcp-config.json (docs.github.com/en/copilot/how-tos/
# copilot-cli/customize-copilot/add-mcp-servers); CodeBuddy `codebuddy mcp add --scope user <name> -- <command> [args...]`,
# `codebuddy mcp remove <name> --scope user` (www.workbuddy.ai/docs/cli/mcp); the last three checked 2026-12-07. The user
# scope holds the entry in every folder, as the access holds every project. RUNS: the program that takes the command.
RUNS={'codex':('codex',),'claude-code':('claude',),'antigravity':('agy',),'github-copilot':('copilot',),'codebuddy':('codebuddy',)}
ADD={'codex':['mcp','add',SERVER,'--'],'claude-code':['mcp','add','--scope','user',SERVER,'--'],'antigravity':['mcp','add',SERVER,'--'],
     'github-copilot':['mcp','add',SERVER,'--'],'codebuddy':['mcp','add','--scope','user',SERVER,'--']}
REMOVE={'codex':['mcp','remove',SERVER],'claude-code':['mcp','remove','--scope','user',SERVER],'antigravity':['mcp','remove',SERVER],
        'github-copilot':['mcp','remove',SERVER],'codebuddy':['mcp','remove',SERVER,'--scope','user']}
# The user's MCP config file of an Agent whose command is not here, from its documentation (checked 2026-12-07): the
# files under the home folder it reads, the first of them that is there (else the first is made), where the servers are
# in it, and Memorive's entry for a command. Antigravity: antigravity.google/docs/mcp. Grok Build: docs.grok.com/build,
# agents window > customization > MCP (2026-11-28). GitHub Copilot CLI: the page above. CodeBuddy: the page above (the
# first file of these that is there is the one it reads; JSONC is allowed, which is read here only when it is plain
# JSON). OpenCode: opencode.ai/docs/mcp-servers and /docs/config (the servers under mcp.servers, where its V2 reads
# them; it has `mcp add` but no command that takes an entry out). DeepSeek Harness 44.7 has neither a command nor a
# file of JSON (its MCP servers are set in its settings or a patch file): its row gives the entry.
CONFIGS={'antigravity':(('.gemini/config/mcp_config.json',),('mcpServers',),lambda c:{'command':c[0],'args':c[1:]}),
         'cursor':(('.cursor/mcp.json',),('mcpServers',),lambda c:{'command':c[0],'args':c[1:]}),
         'github-copilot':(('.copilot/mcp-config.json',),('mcpServers',),lambda c:{'type':'local','command':c[0],'args':c[1:],'tools':['*']}),
         'codebuddy':(('.codebuddy/.mcp.json','.codebuddy/mcp.json','.codebuddy.json'),('mcpServers',),lambda c:{'type':'stdio','command':c[0],'args':c[1:]}),
         'opencode':(('.config/opencode/opencode.json','.config/opencode/opencode.jsonc'),('mcp','servers'),lambda c:{'type':'local','command':list(c)})}
READ=next(p['scopes'] for p in ACCESS_PRESETS if p['id']=='read')
TIMEOUT=60
# What cmd.exe would read in a wrapper's arguments other than as text: such a wrapper is not run.
CMD_SPECIAL=frozenset('"%!^&|<>\r\n')
_busy=threading.Lock()


class Failed(Exception):
    """A step of a switch that did not finish: its code, and the first line of why."""
    def __init__(self,code,detail=''):
        super().__init__(code,detail);self.code,self.detail=code,detail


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


def config_file(agent):
    """The config file of CONFIGS the Agent reads: the first of its files that is there, else the first."""
    paths=[home()/name for name in CONFIGS[agent][0]]
    return next((p for p in paths if p.is_file()),paths[0])


def form(command,agent):
    """What the user copies into an Agent: the form agent_forms gives for it, else the mcpServers entry most
    Agents read (where it goes is the Agent's to say)."""
    return forms(command).get(agent) or {'format':'json','file':None,
        'text':json.dumps({'mcpServers':{SERVER:{'command':command[0],'args':command[1:]}}},ensure_ascii=False,indent=2)+'\n'}


class AgentConnect:
    def __init__(self,ws):
        self.ws=ws;self.store=ws.store;self.developer=ws.developer

    def call(self,method,p):
        if method in {'memo.agent_detect','memo.agent_connected'}:
            if p:
                raise ValueError('API_ARGUMENTS_INVALID')
            return {'agents':self.rows() if method=='memo.agent_detect' else self.connected()}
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
        folder is here. command: switching it on and off runs its own command. file: else the config file Memorive
        writes its entry into. form: what to copy, while it is on and has neither. error and detail: why the switch
        did not finish."""
        known,c=KNOWN.get(identity),next(iter(self.mine(identity,clients)),None)
        command=identity in RUNS and find(RUNS[identity]) is not None
        file=str(config_file(identity)) if identity in CONFIGS and not command else None
        on=bool(c and c['enabled'])
        return {'id':identity,'name':known['name'] if known else c['name'],'agent':identity if known else '',
                'client_id':c['id'] if c else None,'found':bool(known) and self.found(identity),'command':command,'file':file,
                'connected':on,'form':form(self.mcp(c),identity) if on and not command and not file else None,
                'error':error,'detail':detail}

    def rows(self):
        """The table: the Agents of KNOWN found here or with an access, then those added by name. A row that is on has
        reach: whether a host has loaded Memorive with its access since it was switched on, and what that host found
        (client_receipts.py); connected says only that it is on."""
        from memorive.research.workspace import client_receipts
        clients=self.store.list('developer_client')
        receipts={r['id']:r for r in self.store.list(client_receipts.KIND)}
        on={c['id']:c for c in clients if c['enabled']}
        named=sorted((c for c in clients if not c.get('agent')),key=lambda c:c['name'].casefold())
        rows=[self.row(a,clients=clients) for a in KNOWN if self.mine(a,clients) or self.found(a)]+[self.row(c['id'],clients=clients) for c in named]
        return [dict(r,reach=client_receipts.reach(on[r['client_id']],receipts.get(r['client_id'])) if r['connected'] else None) for r in rows]

    def connected(self):
        """The rows switched on, in the table's order: id (as the row's), name, agent ('' for one added by name), client_id."""
        clients=[c for c in self.store.list('developer_client') if c['enabled']]
        known=[(a['id'],a['name'],a['id'],next(c['id'] for c in clients if c.get('agent')==a['id']))
               for a in AGENTS if any(c.get('agent')==a['id'] for c in clients)]
        named=sorted(((c['id'],c['name'],'',c['id']) for c in clients if not c.get('agent')),key=lambda r:r[1].casefold())
        return [dict(zip(('id','name','agent','client_id'),r)) for r in known+named]

    def turn(self,c,enabled):
        return self.developer.save(dict({k:c.get(k,'') for k in CLIENT_FIELDS},enabled=enabled),c['id'],c['revision'])

    def mcp(self,c):
        return self.developer.config(c['id'])['command']+['--mcp']

    def skills(self):
        return SkillTargets(developer_folder().parent/'skills'/SKILL,self.store.root,home())

    def connect(self,identity):
        mine=self.mine(identity)
        if identity not in KNOWN and not mine:
            raise ValueError('AGENT_NOT_FOUND')
        before=mine[0] if mine else None
        was_on=bool(before and before['enabled'])
        c=before if was_on else self.turn(before,True) if before else self.developer.save({
            'name':KNOWN[identity]['name'],'enabled':True,'agent':identity,'projects':list(ALL_PROJECTS),'connection_ids':[],'scopes':list(READ)})
        if identity not in KNOWN:
            return self.row(identity)
        try:
            self.entry(identity,self.mcp(c))
            skills=self.skills()
            try:   # a copy that is already the shipped one stays (no backup of it on every switch)
                if state(skills.home/KNOWN[identity]['skills']/SKILL,tree_hash(skills.shipped))!='current':
                    skills.install(agent=identity)
            except OSError as e:
                try:
                    self.entry(identity,None)
                except Failed:
                    pass
                raise Failed('SKILL_INSTALL_FAILED',str(e)[:200])
        except Failed as e:
            # Off also when it was on: its entry was taken out before the new one failed to go in.
            self.turn(c,False)
            return self.row(identity,e.code,e.detail)
        return self.row(identity)

    def disconnect(self,identity):
        mine=self.mine(identity)
        if identity not in KNOWN and not mine:
            raise ValueError('AGENT_NOT_FOUND')
        for c in mine:
            if c['enabled']:
                self.turn(c,False)
        if identity not in KNOWN:
            return self.row(identity)
        failed=None
        try:
            self.entry(identity,None)
        except Failed as e:
            failed=e
        try:
            self.skills().remove(identity)
        except OSError as e:
            failed=failed or Failed('SKILL_REMOVE_FAILED',str(e)[:200])
        return self.row(identity,*((failed.code,failed.detail) if failed else ()))

    def entry(self,identity,command):
        """Add Memorive to the Agent's MCP servers (command: how the Agent starts it) or take it out (None): by the
        Agent's own command when its program is on PATH, else in its config file; nothing for an Agent with neither."""
        program=find(RUNS[identity]) if identity in RUNS else None
        if program is None:
            if identity in CONFIGS:
                self.edit(identity,command)
            return
        try:
            # An entry of an earlier connection, or one the user wrote, would make the Agent refuse the new one.
            done,detail=run(program,REMOVE[identity])
            if command is not None:
                done,detail=run(program,ADD[identity]+command)
        except ValueError as e:
            raise Failed(str(e))
        if not done:
            raise Failed('AGENT_COMMAND_FAILED',detail)

    def edit(self,identity,command):
        """Write Memorive's entry into the Agent's config file (command), or take it out (None). Before the file is
        changed it is copied to agent_config_backups/<time>-<id>/; the other entries and settings stay as they are
        (the file is written again as JSON). A file that is not plain JSON, or whose servers are not a table, is left
        as it is."""
        names,keys,make=CONFIGS[identity]
        path=config_file(identity)
        try:
            data=json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
        except (OSError,ValueError) as e:
            raise Failed('AGENT_CONFIG_FAILED',f'{path.name}: {e}'[:200])
        place=data
        for key in keys:
            if not isinstance(place,dict) or not isinstance(place.get(key,{}),dict):
                raise Failed('AGENT_CONFIG_FAILED',f'{path.name}: {key} is not a table')
            place=place.setdefault(key,{})
        if (place.get(SERVER)==make(command)) if command is not None else SERVER not in place:
            return
        if command is None:
            del place[SERVER]
        else:
            place[SERVER]=make(command)
        try:
            if path.is_file():
                (backup_folder(self.store.root/'agent_config_backups',identity)/path.name).write_bytes(path.read_bytes())
            path.parent.mkdir(parents=True,exist_ok=True)
            temp=path.with_name(path.name+'.memorive-tmp')
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            os.replace(temp,path)
        except OSError as e:
            raise Failed('AGENT_CONFIG_FAILED',str(e)[:200])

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
