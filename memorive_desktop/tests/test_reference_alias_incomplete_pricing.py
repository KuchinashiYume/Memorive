import copy

import pytest

from memorive.desktop.settings.reference_pricing import enrich_records


@pytest.mark.parametrize("bad,alias_diff", [("alias", False), ("target", False), ("both", False),
                                           (None, False), (None, True)])
def test_incomplete_alias_quote_keeps_independent_catalog_rows(bad, alias_diff):
    good = {"prompt": 1, "completion": 2}
    alias = {"prompt": 1} if bad in {"both", "alias"} else dict(good, prompt=3 if alias_diff else 1)
    target = {} if bad in {"both", "target"} else good
    catalog = [{"model_id": "group/target", "operational": {"pricing": target}},
               {"model_id": "group/alias", "operational": {"pricing": alias, "alias_target": "group/target"}},
               {"model_id": "group/other", "operational": {"pricing": good}}]
    original = copy.deepcopy(catalog)
    calls = []

    def fetch(identifier, _url):
        calls.append(identifier)
        return {"data": {"id": identifier, "endpoints": [{"pricing": good}]}}, {}

    rows = enrich_records(catalog, fetch, max_workers=1)
    assert catalog == original and set(calls) == {"group/other", "group/target"}
    assert [r["model_id"] for r in rows] == [r["model_id"] for r in catalog]
    target_quote, alias_quote, other_quote = [r["operational"]["regular_pricing"] for r in rows]
    assert other_quote["status"] == "VERIFIED"
    assert target_quote["status"] == ("UNVERIFIED" if bad in {"target", "both"} else "VERIFIED")
    if bad:
        assert alias_quote["status"] == "UNVERIFIED"
        assert alias_quote["reason"] == "REFERENCE_PRICE_NUMBER_INVALID"
    else:
        assert alias_quote["status"] == "VERIFIED"
        assert alias_quote["alias_catalog_quote_matches_target"] is (not alias_diff)
        assert alias_quote["resolved_catalog_quote_sha256"] == target_quote["catalog_quote_sha256"]
