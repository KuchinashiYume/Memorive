"""The number quoted in a card-gap result belongs to the PDF whose hash it carries."""
from hashlib import sha256

from memorive.documents.data_review import pdf_assist
from memorive.documents.data_review.engine import digest
from memorive.documents.data_review.store import ReviewStore
from tests.modules.document_processing.made_pdf import text_pdf


def setup_gap(tmp_path):
    source = text_pdf(tmp_path / "entry.pdf", "Trial size, n = 25.")
    version = sha256(source.read_bytes()).hexdigest().upper()
    gap = dict(rule_id="ratio", parameter="denominator", card_omission_id="omitted",
               reason="REMOVED", pages=[1], label="n", source_sha256=version)
    return source, version, gap, ReviewStore(tmp_path / "store")


def test_replace_between_hash_and_page_read(tmp_path, monkeypatch):
    source, version, gap, store = setup_gap(tmp_path)
    replacement = text_pdf(tmp_path / "replacement.pdf", "Trial size, n = 49.")
    original_reader = pdf_assist.open_pdf
    inputs = []

    def replace_then_open(value):
        inputs.append(type(value))
        replacement.replace(source)
        return original_reader(value)

    monkeypatch.setattr(pdf_assist, "open_pdf", replace_then_open)
    result = pdf_assist.recover_gap(source, source_sha256=version, gap=gap, cache=store.cache)
    assert result["status"] == "RESOLVED"
    [record] = result["records"]
    assert (record["value"], record["source"]["sha256"], record["source"]["quote"]) == (
        "25", version, "Trial size, n = 25.")
    reread = pdf_assist.recover_gap(source, source_sha256=version, gap=gap, cache=store.cache)
    assert reread == dict(result, cache_reused=True)
    assert len(inputs) == 1


def test_old_cache_cannot_supply_an_unverified_value(tmp_path):
    source, version, gap, store = setup_gap(tmp_path)
    old_key = digest(dict(kind="RawPDFAssist-v4", source_sha256=version, gap=gap, max_pages=2))
    old = {"status": "RESOLVED", "records": [{"value": "49"}]}
    store.cache(old_key, old)
    result = pdf_assist.recover_gap(source, source_sha256=version, gap=gap, cache=store.cache)
    assert result["records"][0]["value"] == "25"
    assert store.cache(old_key) == old


def test_wrong_source_hash_is_not_cached_or_parsed(tmp_path, monkeypatch):
    source, version, gap, store = setup_gap(tmp_path)
    text_pdf(tmp_path / "other.pdf", "Trial size, n = 49.").replace(source)
    monkeypatch.setattr(pdf_assist, "open_pdf", lambda *_: (_ for _ in ()).throw(AssertionError("parsed")))
    assert pdf_assist.recover_gap(source, source_sha256=version, gap=gap, cache=store.cache) == {
        "status": "UNRESOLVED", "reason": "PDF_SOURCE_HASH_MISMATCH"}
    with store.connect() as db:
        assert db.execute("select count(*) from review_cache").fetchone()[0] == 0
