from urllib.parse import parse_qs, urlsplit

import pytest

from memorive.research.discovery.live_metadata_transport import TransportPolicy, build_url


@pytest.mark.parametrize("provider,params", [
    ("ARXIV", {"search_query": 'all:"C++ programming" AND ti:计算', "max_results": 2}),
    ("CROSSREF", {"query.title": "C+ and C++", "rows": 1, "mailto": "research+group@example.invalid"}),
    ("CROSSREF", {"query": "peroxide & salts", "cursor": "a+b/c==", "rows": 2}),
    ("ARXIV", {"search_query": 'all:"plain text"', "max_results": 1}),
])
def test_encoded_url_carries_the_frozen_field_values(provider, params):
    uri = build_url(provider, params, TransportPolicy())
    fields = parse_qs(urlsplit(uri).query)
    assert fields == {key: [str(value)] for key, value in params.items()}
    assert '"' not in uri
