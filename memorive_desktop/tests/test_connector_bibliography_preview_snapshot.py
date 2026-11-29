import hashlib

import pytest

from memorive.research.workspace import connections, bibliography
from tests.test_connections import workspace, vault


@pytest.mark.parametrize("change, extension", [(True, ".ris"), (True, ".bib"), (False, ".ris"), (False, ".bib")])
def test_commit_uses_the_same_bibliography_bytes_that_supplied_the_preview(workspace, vault, monkeypatch, change, extension):
    path = vault / ("selected" + extension)
    original = (b"\xef\xbb\xbfTY  - JOUR\r\nTI  - Earlier\r\nID  - one\r\nER  -\r\n" if extension == ".ris"
                else b"@article{one,title={Earlier},abstract={first\r\nsecond}}\r\n")
    changed = original.replace(b"Earlier", b"Updated")
    path.write_bytes(original)
    expected = bibliography.parse(path)
    if extension == ".bib":
        assert expected[0]["abstract"] == "first\nsecond"
    parse = connections.parse
    def swap_after_parse(source):
        result = parse(source)
        if change:
            second = vault / "replacement"
            second.write_bytes(changed)
            second.replace(path)
        return result
    monkeypatch.setattr(connections, "parse", swap_after_parse)
    api = workspace.connections
    connection = api.save("default", "References", "bibliography", str(vault))
    preview = api.preview(connection["id"], bibliography=str(path))
    assert preview["items"][0]["title"] == expected[0]["title"] == "Earlier"
    assert preview["bindings"][0]["hash"] == hashlib.sha256(original).hexdigest()
    if change:
        with pytest.raises(ValueError, match="PREVIEW_SOURCE_CHANGED"):
            api.commit(preview["id"], preview["preview_hash"])
        assert not workspace.store.list("connector_job", "default")
    else:
        assert api.commit(preview["id"], preview["preview_hash"])["status"] == "COMPLETE"
