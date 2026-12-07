"""How an external access is told to an agent: the same command, in the form each agent reads (developer_api.config).

COMPATIBILITY (兼容): the forms belong to the agents. Checked 2026-11-25: `codex mcp add --help` and ~/.codex/config.toml (Codex
0.167), `claude mcp add --help` and .mcp.json (Claude Code 2.1), the READMEs of @deepseek-ai/dsh-mcp-client and @deepseek-ai/dsh
0.2.2 (a patch file with an insert; the desktop app's is its desktop profile's, checked 2026-12-08). Antigravity, checked 2026-12-07 at antigravity.google/docs/mcp: the App, the IDE and the CLI
read ~/.gemini/config/mcp_config.json (mcpServers, command and args for a local server). tests/test_research_settings.py reads
them back with a reader of each format.
"""
import json

AGENTS = ('codex', 'claude-code', 'deepseek-harness', 'antigravity')


def forms(command):
    """{agent: {'format', 'file' to put it in, 'text'}} for a command (a list: program, arguments)."""
    quoted = lambda value: json.dumps(value, ensure_ascii=False)  # a JSON string or list is one of TOML and of YAML as well
    program, arguments = command[0], command[1:]
    servers = lambda: json.dumps({'mcpServers': {'memorive': {'command': program, 'args': arguments}}}, ensure_ascii=False, indent=2) + '\n'
    return {
        'codex': {'format': 'toml', 'file': '~/.codex/config.toml',
                  'text': f'[mcp_servers.memorive]\ncommand = {quoted(program)}\nargs = {quoted(arguments)}\n'},
        'claude-code': {'format': 'json', 'file': '.mcp.json', 'text': servers()},
        'deepseek-harness': {'format': 'yaml', 'file': '~/.dsh/profiles/desktop/cordis.patch.yml',
                             'text': "- insert:\n    - id: mcp-memorive\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n        serverName: memorive\n"
                                     f'        transport: stdio\n        command: {quoted(program)}\n        args: {quoted(arguments)}\n'},
        'antigravity': {'format': 'json', 'file': '~/.gemini/config/mcp_config.json', 'text': servers()},
    }
