"""Inherited stdio for the windowed Memorive executable; never allocates a console."""
import os,sys,io
from pathlib import Path

def attach_stdio():
    if os.name!='nt':
        return
    import ctypes,msvcrt
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.GetStdHandle.argtypes=[wintypes.DWORD]
    k.GetStdHandle.restype=wintypes.HANDLE
    k.GetCurrentProcess.restype=wintypes.HANDLE
    k.DuplicateHandle.argtypes=[wintypes.HANDLE,wintypes.HANDLE,wintypes.HANDLE,ctypes.POINTER(wintypes.HANDLE),wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    k.DuplicateHandle.restype=wintypes.BOOL
    for attr,number,mode in [('stdin',-10,'r'),('stdout',-11,'w'),('stderr',-12,'w')]:
        stream=getattr(sys,attr)
        if stream is not None and not stream.closed:
            continue
        handle=k.GetStdHandle(wintypes.DWORD(number))
        duplicate=wintypes.HANDLE()
        if not handle or handle==wintypes.HANDLE(-1).value:
            raise RuntimeError('MEMO_STDIO_REQUIRED')
        process=k.GetCurrentProcess()
        if not k.DuplicateHandle(process,handle,process,ctypes.byref(duplicate),0,False,2):
            raise ctypes.WinError(ctypes.get_last_error())
        fd=msvcrt.open_osfhandle(duplicate.value,os.O_BINARY|(os.O_RDONLY if mode=='r' else os.O_WRONLY))
        setattr(sys,attr,io.TextIOWrapper(os.fdopen(fd,mode+'b'),encoding='utf-8',newline='\n',write_through=True))

def own_workspace():
    """The research workspace of this program's own data."""
    from memorive.platform.folders import ProfileFolderManager
    from update_startup import own_state
    return ProfileFolderManager(own_state()/'profile').path_for('WORKSPACE')/'research_workspace'

def workspace_now(named):
    """The workspace an agent names, where it is now. COMPATIBILITY (兼容): configurations made by earlier versions,
    and those of the Obsidian and Zotero companions, have its path; the data may have been moved since."""
    from active_place import active_place
    from data_move.record import below,former_data
    from product_identity import _owned_path,data_root,profile_namespace
    place=active_place(_owned_path(sys.executable))
    for folder in former_data(place.program):
        inside=below(named,folder)
        if inside is not None:
            return str(data_root(place,profile_namespace())/inside)
    return named

def _with_workspace(arguments):
    """An agent that names no workspace opens the program's own."""
    for i,value in enumerate(arguments):
        if value=='--workspace' and i+1<len(arguments):
            return arguments[:i+1]+[workspace_now(arguments[i+1])]+arguments[i+2:]
        if value.startswith('--workspace='):
            return arguments[:i]+['--workspace='+workspace_now(value.partition('=')[2])]+arguments[i+1:]
    return ['--workspace',str(own_workspace())]+arguments

def _run():
    attach_stdio()
    from memorive.research.workspace.agent_entry import main as run
    arguments=[v for v in sys.argv[1:] if v!='--memo-agent']
    sys.argv=[sys.argv[0]]+_with_workspace(arguments)
    if arguments==['--setup-card-cli']:
        from update_startup import own_state
        return run(own_profile=lambda: own_state()/'profile')
    if '--mcp' in sys.argv or ('--call' in sys.argv and 'memo.read_evidence' in sys.argv):
        from memorive.research.workspace.evidence_links import start_packaged_listener
        from argparse import ArgumentParser
        workspace_arg = ArgumentParser(add_help=False)
        workspace_arg.add_argument('--workspace', type=Path)
        named, _ = workspace_arg.parse_known_args(sys.argv[1:])
        if named.workspace.resolve() == own_workspace().resolve():
            start_packaged_listener(named.workspace)
    return run()

def main():
    from memorive.research.workspace.agent_entry import entrypoint
    return entrypoint(_run)
