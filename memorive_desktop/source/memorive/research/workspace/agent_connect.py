"""The Agents on this computer and their accesses, for the settings page's normal mode (window only): a table of
one row per Agent, each with a switch, and the Agents switched on (for the research page's hand-off).

An Agent of skill_install.AGENTS or APPS is found when one of its programs is on PATH, one of its home folders is there
or its desktop app is installed (APP_HERE); it has a row while it is found or has an access. Switching a row on turns on
its access (a new one can read and make cards in every project; one it already has is turned on as it was set), adds Memorive to the Agent's
MCP servers and installs the memo-research Skill for it; switching off turns the access off, takes that entry out and
moves the Skill to the backups. The entry is added by the Agent's own command when its program is on PATH or comes with
its desktop app (RUNS, program), else written into its config files (CONFIGS: each file as it was is copied to the
backups first, and only Memorive's entry is ever written or taken out); an Agent with neither gets the entry on its
row, for the user to copy. An Agent found nowhere is added by its name alone; its access is its row (no entry and no
Skill: where they go is that Agent's to say).
"""
import json,os,re,subprocess,threading,tomllib
from pathlib import Path
import yaml
from memorive.models.cli.windows import native_process_path,template_command
from memorive.platform import windows_paths
from memorive.research.workspace.agent_forms import forms
from memorive.research.workspace.developer_api import ALL_CONNECTIONS,ALL_PROJECTS,CARD_ACCESS,CLIENT_FIELDS,developer_folder
from memorive.research.workspace.skill_install import AGENTS,APPS,SKILL,SkillTargets,backup_folder,present,state,tree_hash

METHODS=frozenset({'memo.agent_detect','memo.agent_connect','memo.agent_disconnect','memo.agent_add','memo.agent_connected'})
SERVER='memorive'
KNOWN={a['id']:a for a in (*AGENTS,*APPS)}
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
# The user's MCP config files of an Agent whose command is not here, from its documentation or its program (checked
# 2026-12-07, the desktop apps 2026-12-08): the files it reads, and the change that writes Memorive's entry for a
# command into one of them or takes it out. Antigravity: antigravity.google/docs/mcp; its App makes the file empty.
# Grok Build: docs.grok.com/build, agents window > customization > MCP (2026-11-28). GitHub Copilot CLI: the page above.
# CodeBuddy: the page above (the first file of these that is there is the one it reads; JSONC is allowed, which is read
# here only when it is plain JSON). OpenCode: opencode.ai/docs/mcp-servers and /docs/config (the servers under
# mcp.servers, where its V2 reads them; it has `mcp add` but no command that takes an entry out). Codex: its CLI and its
# desktop app (the ChatGPT app) read $CODEX_HOME/config.toml, else ~/.codex/config.toml. Claude Desktop: the Claude app's
# chat reads claude_desktop_config.json in the app's data folder. DeepSeek Harness 0.2.2 has no command for it: each of
# its profiles reads a patch file, its desktop app the desktop profile's and `dsh headless` the headless profile's.
def first(*names):
    """The file of these under the home folder an Agent reads: the first that is there, else the first."""
    def files():
        paths=[home()/name for name in names]
        return [next((p for p in paths if p.is_file()),paths[0])]
    return files


def codex_files():
    return [Path(os.environ.get('CODEX_HOME') or home()/'.codex')/'config.toml']


def claude_files():
    """claude_desktop_config.json of the Claude app's data folder: the first of its folders that is there (none
    without the app)."""
    folder=next((f for f in claude_folders() if f.is_dir()),None)
    return [folder/'claude_desktop_config.json'] if folder else []


def dsh_files():
    profiles=home()/'.dsh'/'profiles'
    return [profiles/name/'cordis.patch.yml' for name in ('desktop','headless') if (profiles/name).is_dir()]


def in_json(keys,make):
    """The change of a JSON file: Memorive's entry (make: the entry for a command) in the table of the tables keys. The
    file is written again as JSON; an empty one has no servers."""
    def change(text,command):
        data=json.loads(text) if text.strip() else {}
        place=data
        for key in keys:
            if not isinstance(place,dict) or not isinstance(place.get(key,{}),dict):
                raise ValueError(f'{key} is not a table')
            place=place.setdefault(key,{})
        if (place.get(SERVER)==make(command)) if command is not None else SERVER not in place:
            return None
        if command is None:
            del place[SERVER]
        else:
            place[SERVER]=make(command)
        return json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    return change


def notes(lines):
    """Of the lines of an entry taken out of a file, those written for what follows it: the comments it ends with,
    from the first of them on."""
    end=len(lines)
    while end and (not lines[end-1].strip() or lines[end-1].lstrip().startswith('#')):
        end-=1
    rest=lines[end:]
    return rest[next((i for i,line in enumerate(rest) if line.strip()),len(rest)):]


# The header of Memorive's table in a TOML file, or of a table in it: [mcp_servers.memorive], its name quoted or not.
MINE=re.compile(r'''\s*\[\s*mcp_servers\s*\.\s*(?:memorive|"memorive"|'memorive')\s*[\].]''')


def in_toml(text,command):
    """The change of Codex's config.toml: Memorive's tables taken out (the comments they end with stay, for the table
    that follows), then its table written at the end for a command (agent_forms gives it); every other line stays as
    it is."""
    want=None if command is None else {'command':command[0],'args':command[1:]}
    data=tomllib.loads(text)
    servers=data.get('mcp_servers',{})
    if not isinstance(servers,dict):
        raise ValueError('mcp_servers is not a table')
    if servers.get(SERVER)==want:
        return None
    kept,mine=[],None   # mine: the lines of the Memorive tables being read
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith('['):
            if MINE.match(line):
                mine=[] if mine is None else mine
            elif mine is not None:
                kept+=notes(mine);mine=None
        (kept if mine is None else mine).append(line)
    out=''.join(kept+notes(mine or []))
    if want:
        out+=('\n' if out and not out.endswith('\n') else '')+forms(command)['codex']['text']
    # The file is the user's: one that would then read otherwise than meant (Memorive's entry written inline in the
    # table above, a line of a multi-line value taken for a header) is left as it is.
    others=lambda d:{**d,'mcp_servers':{k:v for k,v in d.get('mcp_servers',{}).items() if k!=SERVER}}
    after=tomllib.loads(out)
    if after.get('mcp_servers',{}).get(SERVER)!=want or others(after)!=others(data):
        raise ValueError(f'mcp_servers.{SERVER} is not a table of its own, or a value has lines like a header')
    return out


class Patches(yaml.SafeLoader):
    """Reads a DeepSeek Harness patch file as data, whatever its tags (`!!js` expressions are allowed there)."""


Patches.add_multi_constructor('',lambda loader,tag,node:loader.construct_scalar(node) if isinstance(node,yaml.ScalarNode)
                              else loader.construct_sequence(node) if isinstance(node,yaml.SequenceNode) else loader.construct_mapping(node))
PATCH_ID='mcp-memorive'


def in_patches(text,command):
    """The change of a DeepSeek Harness patch file, a YAML list of patches: Memorive's patch (the one that inserts its MCP
    client as mcp-memorive, agent_forms gives it) taken out, then written at the end for a command; every other line
    stays as it is."""
    load=lambda t:yaml.load(t,Loader=Patches) or []
    named=lambda p:isinstance(p,dict) and isinstance(p.get('insert'),list) and any(isinstance(e,dict) and e.get('id')==PATCH_ID for e in p['insert'])
    ours=lambda p:named(p) and list(p)==['insert'] and len(p['insert'])==1
    patches=load(text)
    if not isinstance(patches,list):
        raise ValueError('it is not a list of patches')
    if any(named(p) and not ours(p) for p in patches):
        raise ValueError(f'{PATCH_ID} is inserted with other entries')
    want=[] if command is None else load(forms(command)['deepseek-harness']['text'])
    others=[p for p in patches if not ours(p)]
    if [p for p in patches if ours(p)]==want:
        return None
    # A patch runs from its line "- " to the next; a list written empty as [] is taken away. The comments Memorive's
    # patch ends with stay, for the patch that follows.
    lines=re.sub(r'^\[\][ \t]*$','',text,flags=re.M).splitlines(keepends=True)
    starts=[i for i,line in enumerate(lines) if re.match(r'-(\s|$)',line)]+[len(lines)]
    each=[lines[a:b] for a,b in zip(starts,starts[1:])]
    out=''.join(lines[:starts[0]])+''.join(''.join(notes(p) if ours(load(''.join(p))[0]) else p) for p in each)
    if want:
        out+=('\n' if out and not out.endswith('\n') else '')+forms(command)['deepseek-harness']['text']
    # The file is the user's: one whose patches would then read otherwise (not one to a line "- ") is left as it is.
    if load(out)!=others+want:
        raise ValueError('its patches are not one to a line "- "')
    return out


stdio=lambda c:{'command':c[0],'args':c[1:]}
CONFIGS={'antigravity':(first('.gemini/config/mcp_config.json'),in_json(('mcpServers',),stdio)),
         'cursor':(first('.cursor/mcp.json'),in_json(('mcpServers',),stdio)),
         'github-copilot':(first('.copilot/mcp-config.json'),in_json(('mcpServers',),lambda c:{'type':'local','command':c[0],'args':c[1:],'tools':['*']})),
         'codebuddy':(first('.codebuddy/.mcp.json','.codebuddy/mcp.json','.codebuddy.json'),in_json(('mcpServers',),lambda c:{'type':'stdio','command':c[0],'args':c[1:]})),
         'opencode':(first('.config/opencode/opencode.json','.config/opencode/opencode.jsonc'),in_json(('mcp','servers'),lambda c:{'type':'local','command':list(c)})),
         'codex':(codex_files,in_toml),
         'claude-desktop':(claude_files,in_json(('mcpServers',),stdio)),
         'deepseek-harness':(dsh_files,in_patches)}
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


def account(name):
    """LOCALAPPDATA or APPDATA of the Windows account, as Windows gives it: the packaged Memorive sets those variables
    to its own data folder."""
    return (windows_paths.known_folder(name) if os.name=='nt' else None) or home()/'AppData'/{'LOCALAPPDATA':'Local','APPDATA':'Roaming'}[name]


def local():
    """The account's %LOCALAPPDATA%, where the desktop apps are installed and keep their data."""
    return account('LOCALAPPDATA')


# The Claude app's Store packages, in the app's order (its app.asar, 2026-12-08).
CLAUDE_PACKAGES=('Claude_pzs8sxrjxfjjc','AnthropicPBC.Claude_fnn82j28hfe8t')


def claude_folders():
    """The Claude app's data folders, in the app's order (its app.asar, 2026-12-08): the Store app's
    %LOCALAPPDATA%\\Claude-Data\\<package>, which it uses whenever it is there (it moves its data there from the
    others, leaving a .user-data-left mark); the older installer's %APPDATA%\\Claude; the older Store app's, in its
    package."""
    return [*(local()/'Claude-Data'/p.lower() for p in CLAUDE_PACKAGES),account('APPDATA')/'Claude',
            *(local()/'Packages'/p/'LocalCache'/'Roaming'/'Claude' for p in CLAUDE_PACKAGES)]


def find(programs,folders=None):
    """The first of these programs in these folders (else the folders of PATH), in their order; None when none is there."""
    names=[p+e for p in programs for e in ('.exe','.cmd','.bat')] if os.name=='nt' else list(programs)
    for folder in os.environ.get('PATH','').split(os.pathsep) if folders is None else folders:
        folder=str(folder).strip().strip('"')
        if folder and Path(folder).is_absolute():
            for name in names:
                if (Path(folder)/name).is_file():
                    return Path(folder)/name
    return None


def program(agent):
    """The program that takes the Agent's own command: its CLI on PATH, else, for Claude Code, the Claude app's copy
    of it, which writes the same ~/.claude.json."""
    if agent not in RUNS:
        return None
    return find(RUNS[agent]) or (claude_app_code() if agent=='claude-code' else None)


def claude_app_code():
    """The Claude Code the Claude app runs in its Code tab: Claude-Data\\<package>\\claude-code\\<version>\\<build>\\
    claude.exe, the newest build first."""
    builds=[b for p in CLAUDE_PACKAGES for b in (local()/'Claude-Data'/p.lower()/'claude-code').glob('*/*')]
    return find(('claude',),sorted(builds,key=lambda p:p.stat().st_mtime,reverse=True))


# Whether an Agent's desktop app is on this computer (checked 2026-12-08 on Windows). Codex: the ChatGPT app, Store
# package OpenAI.Codex. Claude Code: the Claude app's copy of it; Claude Desktop: the Claude app's data folders.
# DeepSeek Harness: its desktop profile (its install folder is the user's to choose). Antigravity: the App, installed
# for the user.
APP_HERE={'codex':lambda:any(local().glob('Packages/OpenAI.Codex_*')),
          'claude-code':lambda:claude_app_code() is not None,
          'claude-desktop':lambda:any(f.is_dir() for f in claude_folders()),
          'deepseek-harness':lambda:(home()/'.dsh'/'profiles'/'desktop').is_dir(),
          'antigravity':lambda:(local()/'Programs'/'antigravity'/'Antigravity.exe').is_file()}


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
        known=KNOWN[agent]
        return (find(PROGRAMS.get(agent,())) is not None or 'home' in known and present(home(),known)
                or agent in APP_HERE and APP_HERE[agent]())

    def mine(self,identity,clients=None):
        """The accesses of a row: of an Agent of KNOWN, those that name it, the ones on first; else the access of
        that id that names no Agent."""
        clients=self.store.list('developer_client') if clients is None else clients
        if identity in KNOWN:
            return sorted((c for c in clients if c.get('agent')==identity),key=lambda c:not c['enabled'])
        return [c for c in clients if c['id']==identity and not c.get('agent')]

    def row(self,identity,error=None,detail='',clients=None):
        """id: the Agent's id, or for one added by name the id of its access (agent ''). found: its program, home
        folder or desktop app is here; desktop: its desktop app is. command: switching it on and off runs its own
        command. file: else the (first) config file Memorive writes its entry into. form: what to copy, while it is on
        and has neither. error and detail: why the switch did not finish."""
        known,c=KNOWN.get(identity),next(iter(self.mine(identity,clients)),None)
        command=program(identity) is not None
        files=CONFIGS[identity][0]() if identity in CONFIGS and not command else []
        on=bool(c and c['enabled'])
        return {'id':identity,'name':known['name'] if known else c['name'],'agent':identity if known else '',
                'client_id':c['id'] if c else None,'found':bool(known) and self.found(identity),
                'desktop':identity in APP_HERE and APP_HERE[identity](),'command':command,'file':str(files[0]) if files else None,
                'connected':on,'form':form(self.mcp(c),identity) if on and not command and not files else None,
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
               for a in KNOWN.values() if any(c.get('agent')==a['id'] for c in clients)]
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
            'name':KNOWN[identity]['name'],'enabled':True,'agent':identity,'projects':list(ALL_PROJECTS),'connection_ids':list(ALL_CONNECTIONS),'scopes':list(CARD_ACCESS)})
        if identity not in KNOWN:
            return self.row(identity)
        try:
            self.entry(identity,self.mcp(c))
            skills=self.skills()
            try:   # a copy that is already the shipped one stays (no backup of it on every switch); APPS have no folder
                if 'skills' in KNOWN[identity] and state(skills.home/KNOWN[identity]['skills']/SKILL,tree_hash(skills.shipped))!='current':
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
            if 'skills' in KNOWN[identity]:
                self.skills().remove(identity)
        except OSError as e:
            failed=failed or Failed('SKILL_REMOVE_FAILED',str(e)[:200])
        return self.row(identity,*((failed.code,failed.detail) if failed else ()))

    def entry(self,identity,command):
        """Add Memorive to the Agent's MCP servers (command: how the Agent starts it) or take it out (None): by the
        Agent's own command when its program is here, else in its config files; nothing for an Agent with neither."""
        runs=program(identity)
        if runs is None:
            if identity in CONFIGS:
                self.edit(identity,command)
            return
        try:
            # An entry of an earlier connection, or one the user wrote, would make the Agent refuse the new one.
            done,detail=run(runs,REMOVE[identity])
            if command is not None:
                done,detail=run(runs,ADD[identity]+command)
        except ValueError as e:
            raise Failed(str(e))
        if not done:
            raise Failed('AGENT_COMMAND_FAILED',detail)

    def edit(self,identity,command):
        """Write Memorive's entry into each of the Agent's config files (command), or take it out (None). Before a file
        is changed it is copied to agent_config_backups/<time>-<id>/; the other entries and settings stay as they are,
        and so do its line endings. A file the change cannot read, or would not read back as meant, is left as it is."""
        files,change=CONFIGS[identity]
        paths=files()
        for path in paths:
            try:
                raw=path.read_bytes() if path.is_file() else b''
                text=change(raw.decode('utf-8-sig').replace('\r\n','\n'),command)
            except (OSError,ValueError,yaml.YAMLError) as e:
                raise Failed('AGENT_CONFIG_FAILED',f'{path.name}: {e}'[:200])
            if text is None:
                continue
            try:
                if raw:   # two files of one Agent (DeepSeek Harness's profiles) are told apart by their folders
                    label=identity if len(paths)==1 else f'{identity}-{path.parent.name}'
                    (backup_folder(self.store.root/'agent_config_backups',label)/path.name).write_bytes(raw)
                path.parent.mkdir(parents=True,exist_ok=True)
                temp=path.with_name(path.name+'.memorive-tmp')
                temp.write_bytes(text.replace('\n','\r\n' if b'\r\n' in raw or not raw and os.name=='nt' else '\n').encode('utf-8'))
                os.replace(temp,path)
            except OSError as e:
                raise Failed('AGENT_CONFIG_FAILED',str(e)[:200])

    def add(self,name):
        """An Agent by its name: one of KNOWN (its name or id) is switched on as its row is; an access of that name
        is turned on; else a new access of that name is made, switched on."""
        key=name.strip().casefold()
        agent=next((a['id'] for a in KNOWN.values() if key in {a['id'],a['name'].casefold()}),None)
        same=next((c for c in self.store.list('developer_client') if not c.get('agent') and c['name'].strip().casefold()==key),None)
        if agent or same:
            return self.connect(agent or same['id'])
        c=self.developer.save({'name':name,'enabled':True,'agent':'','projects':list(ALL_PROJECTS),'connection_ids':list(ALL_CONNECTIONS),'scopes':list(CARD_ACCESS)})
        return self.row(c['id'])
