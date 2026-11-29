"""Earlier stored identifiers stay intact in a catalog conflict report."""


def test_conflict_names_preserve_the_whole_stored_id(tmp_path):
    from memorive.platform.records.catalog import Catalog
    from memorive.platform.records.datafiles import references

    catalog = Catalog(tmp_path / "catalog.sqlite3")
    identities = ["old project entry", "K-3"]
    with catalog.tx() as db:
        for identity in identities:
            catalog.put(db, kind="knowledge", identity=identity, project="p", path="note.md",
                        revision=1, status="active", refs=references({"replaces": "K-0"}))
    conflicts = catalog.conflicts()
    assert len(conflicts) == 1 and conflicts[0]["replaced"] == "K-0"
    assert sorted(conflicts[0]["records"]) == sorted("knowledge:" + identity for identity in identities)
