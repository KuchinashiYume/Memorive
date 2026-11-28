"""The metadata sources discovery can search: PRESETS (name, endpoint, key variable; only Web of Science
needs a key), CATALOG for the settings page and SELECTABLE. transport.py and the settings' literature
source slots use them.
"""
PRESETS = {
    'arxiv': ('arXiv', 'https://export.arxiv.org/api/query', ''),
    'crossref': ('Crossref', 'https://api.crossref.org/works', ''),
    'web-of-science': ('Web of Science Starter', 'https://api.clarivate.com/apis/wos-starter/v1/documents', 'WOS_API_KEY'),
}
CATALOG = tuple((p, v[0], '官方文献元数据', 'CONNECTOR_BUILT', 'memorive.research.discovery.transport')
                for p,v in PRESETS.items())
SELECTABLE = frozenset(PRESETS)
