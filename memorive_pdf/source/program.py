"""Memorive-PDF.exe.

    Memorive-PDF.exe                              tells Memorive where this program is (memorive_pdf/place.py)
    Memorive-PDF.exe convert REQUEST RESPONSE     converts a PDF; Memorive starts it so

REQUEST is a JSON file: {"format": 1, "source": the PDF, "source_sha256": its hash}. RESPONSE is a new file, also JSON:
{"format": 1, "status": "PASS", "markdown": text, "report": {"engine_version", "pages_total", "warnings",
"page_details"}} or {"format": 1, "status": "ERROR", "error_type": name, "error_message": text}. The exit code is 0 or 1.
"""
import hashlib
import json
import sys
from pathlib import Path

from memorive_pdf import FORMAT


def convert(request, response) -> int:
    source, answer = "", {"format": FORMAT, "status": "ERROR"}
    try:
        asked = json.loads(Path(request).read_text(encoding="utf-8"))
        if asked["format"] != FORMAT:
            raise ValueError("FORMAT")
        source = asked["source"]
        with open(source, "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != asked["source_sha256"]:
                raise ValueError("SOURCE_CHANGED")
        from memorive_pdf.conversion import convert as convert_pdf
        markdown, report = convert_pdf(source)
        answer.update(status="PASS", markdown=markdown, report=report)
    except Exception as error:
        answer.update(error_type=type(error).__name__, error_message=_without_path(str(error), source))
    with open(response, "x", encoding="utf-8") as stream:
        json.dump(answer, stream, ensure_ascii=False)
    return 0 if answer["status"] == "PASS" else 1


def _without_path(text, source):
    """MuPDF's messages name the whole path of the PDF, and the message goes into the paper's report."""
    for path in (source, repr(source)[1:-1]):
        if path:
            text = text.replace(path, Path(source).name)
    return text


def main(args) -> int:
    if len(args) == 3 and args[0] == "convert":
        return convert(args[1], args[2])
    if args:
        return 2
    from memorive_pdf.place import register_and_say
    return register_and_say()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
