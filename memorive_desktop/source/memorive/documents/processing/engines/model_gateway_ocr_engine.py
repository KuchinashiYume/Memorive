"""OCR of pictures and scans through the model gateway, never a model SDK. Until
OCR_VIA_MODEL_GATEWAY_READY, such files stop before they reach it; nothing falls back to another
OCR.
"""
from __future__ import annotations

import hashlib
import mimetypes

from memorive.models.ocr_transcription import declined_transcription, transcription_engine
from memorive.documents.processing.errors import DocumentProcessingError
from memorive.documents.processing.engines.base import ConvertEngine
from memorive.documents.processing.engines import register
from memorive.documents.processing.types import ConvertReport, RawObject


@register
class ModelGatewayOcrEngine(ConvertEngine):
    name = "model_gateway_ocr"

    def convert(self, raw: RawObject) -> tuple[str, ConvertReport]:
        from memorive.models.gateway import ocr
        from memorive.models.gateway.errors import OcrOwnershipBlocked

        if raw.meta.data_ownership != "self":
            raise OcrOwnershipBlocked(
                "受托图片禁止远程 OCR；已在读取图片字节前挡下。"
            )
        image_bytes = raw.path.read_bytes()
        source_sha256 = hashlib.sha256(image_bytes).hexdigest()
        mime_type = mimetypes.guess_type(raw.path.name)[0] or "image/png"
        resp = ocr(
            "ocr",
            image_bytes,
            mime_type=mime_type,
            page_number=1,
            source_sha256=source_sha256,
            data_ownership=raw.meta.data_ownership,
        )
        text = resp.get("text", "")
        if declined_transcription(text):
            raise DocumentProcessingError("OCR_TRANSCRIPTION_DECLINED")
        model = transcription_engine(resp)
        report = ConvertReport(
            engine=f"{self.name}+deepseek_ocr" if model == "deepseek-ai/DeepSeek-OCR" else self.name,
            pages_total=1,
            pages_failed=[],
            warnings=[],
            complete=True,
            page_details=[{
                "page_number": 1,
                "source_sha256": source_sha256,
                "ocr_text_sha256": hashlib.sha256(
                    text.encode("utf-8")
                ).hexdigest(),
                "ocr_response_sha256": resp["response_sha256"],
                "ocr_request_id": resp.get("request_id"),
                "selected_engine": model,
                "selection_reason": "image_requires_ocr",
            }],
        )
        return text, report
