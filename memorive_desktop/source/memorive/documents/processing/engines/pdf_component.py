"""Memorive-PDF, from this side: finding the program, starting it and reading its answer.

Memorive-PDF (memorive_pdf/ at the top of the repository) is a program of its own, under its own licence. With PyMuPDF
it converts what PDFium cannot: papers in two families of old fonts, and files PDFium cannot open. pdfium_engine.py
asks for it. Users download it from the release page and open it once; from then on it is found by the record it wrote
(memorive_pdf/place.py there). Nothing is imported from it: it is started with a request file and writes an answer file
(program.py there). Without it, or when it fails, PDFium's own result stays.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from memorive.documents.processing.engines import register
from memorive.documents.processing.engines.base import ConvertEngine
from memorive.documents.processing.engines.isolated_pdf import run_owned
from memorive.documents.processing.errors import EngineNotAvailable
from memorive.documents.processing.types import ConvertReport, RawObject
from memorive.models.calls.ledger import execution_interrupt_callback
from memorive.platform.windows_paths import known_folder, windows_io_path

FORMAT = 1       # of the request and the answer, the same as in memorive_pdf/__init__.py
_ENGINE = "pymupdf4llm"


class _Failed(RuntimeError):
    """It was started and gave no answer that can be used."""


def convert(raw: RawObject, reason: str) -> tuple[tuple[str, ConvertReport] | None, str]:
    """The paper's Markdown and report from Memorive-PDF, reason being why it was asked; or None and what the report
    should say about that: nothing when Memorive-PDF is not on this computer."""
    program = _program()
    if program is None:
        return None, ""
    if program["format"] != FORMAT:
        return None, f"这台电脑上的 Memorive-PDF {program['version']} 和这一版 Memorive 配不上"
    try:
        markdown, report = _ask(program["command"], raw.path)
    except _Failed as error:
        return None, f"Memorive-PDF 没有转换成功（{error}）"
    return (markdown, ConvertReport(
        engine=_ENGINE, engine_version=report["engine_version"], pages_total=report["pages_total"],
        warnings=[f"{reason}，由 Memorive-PDF 转换", *report["warnings"]], page_details=report["page_details"])), ""


def _program() -> dict | None:
    """What Memorive-PDF wrote about itself when it was opened; None when it is not there (any more)."""
    folder = known_folder("LOCALAPPDATA")          # of the account: the app's own LOCALAPPDATA is in its data folder
    try:
        record = json.loads((folder / "Memorive-PDF" / "program.json").read_text(encoding="utf-8"))
        program = {name: record[name] for name in ("format", "version", "command")}
        return program if program["command"] and all(Path(part).is_file() for part in program["command"]) else None
    except (OSError, ValueError, LookupError, TypeError):
        return None


def _ask(command: list[str], source: Path) -> tuple[str, dict]:
    with tempfile.TemporaryDirectory(prefix="memorive-pdf-") as folder:
        request, response = Path(folder) / "request.json", Path(folder) / "response.json"
        source = windows_io_path(source)
        with source.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        request.write_text(json.dumps({"format": FORMAT, "source": str(source), "source_sha256": digest}), encoding="utf-8")
        # Without PYTHONPATH and the like: run from its source, Memorive-PDF has an environment of its own.
        environment = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        try:
            code = run_owned([*command, "convert", str(request), str(response)], environment=environment,
                             interrupt=execution_interrupt_callback())
        except OSError as error:
            raise _Failed(f"启动不了，{type(error).__name__}") from error
        try:
            answer = json.loads(response.read_text(encoding="utf-8"))
            if answer["status"] != "PASS":
                raise _Failed(f"{answer['error_type']}: {answer['error_message']}")
            report = answer["report"]
            return answer["markdown"], {name: report[name] for name in (
                "engine_version", "pages_total", "warnings", "page_details")}
        except (OSError, ValueError, LookupError, TypeError) as error:
            raise _Failed(f"没有给出结果，退出码 {code}") from error


@register
class PdfComponentEngine(ConvertEngine):
    """COMPATIBILITY (兼容): convert(engine="pymupdf4llm"), the name from when PyMuPDF was part of the app, asks
    Memorive-PDF (tests/modules/document_processing/test_pdf_component.py)."""

    name = _ENGINE

    def convert(self, raw: RawObject) -> tuple[str, ConvertReport]:
        converted, note = convert(raw, "选了这个引擎")
        if converted is None:
            raise EngineNotAvailable(note or "这台电脑上没有 Memorive-PDF")
        return converted
