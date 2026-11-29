"""External Marker candidates use the page count of the actual PDF reader."""
from pathlib import Path
import json
import pytest
from memorive.documents.processing.document_conversion.models import DocumentConversionError
from memorive.documents.processing.document_structure import contract, service
from tests.modules.document_processing.made_pdf import text_pdf


@pytest.mark.parametrize("declared", [1,2,3])
def test_two_page_candidate_uses_the_physical_pdf(tmp_path, declared):
    source, raw, supplied = tmp_path/"source.pdf", tmp_path/"raw.md", tmp_path/"marker.json"
    text_pdf(source, "Page one.", "Page two.")
    raw.write_bytes(b"Page one.\nPage two.")
    shape = {"bbox":[0,0,600,800],"polygon":[[0,0],[600,0],[600,800],[0,800]]}
    page_info = {str(i):shape for i in range(declared)}
    blocks = [dict(shape, id=f"/page/{i}/Text/0", page=20+i, html=f"<p>Page {i+1}</p>", block_type="Text") for i in range(declared)]
    candidate = {"schema_version":contract.ENVELOPE, "engine":"marker","engine_version":"2.0.0",
                 "source_sha256":contract.file_sha(source), "config":{"mode":"fast","disable_ocr":True,"use_llm":False},
                 "chunks":{"blocks":blocks,"page_info":page_info}}
    supplied.write_text(json.dumps(candidate),encoding="utf8")
    kwargs = dict(source=source,source_sha256=contract.file_sha(source),rawmd=raw,paper_id="P1",
                  conversion_receipt_id="synthetic",mode="marker_chunks",marker_chunks_path=supplied)
    if declared != 2:
        with pytest.raises(DocumentConversionError) as outcome:
            service.write_structure(**kwargs)
        assert outcome.value.code == "STRUCTURE_PAGE_MAPPING_INVALID"
        return
    outcome = service.write_structure(**kwargs)
    checked = service.verify_bundle(outcome["receipt_path"])
    assert checked["status"] == "INTEGRITY_VERIFIED" and checked["page_count"] == checked["block_count"] == 2
    assert [b["physical_page"] for b in json.loads(Path(outcome["structure_path"]).read_bytes())["blocks"]] == [1,2]
