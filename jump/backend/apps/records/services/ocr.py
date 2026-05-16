"""PaddleOCR text extraction for kidney/liver ultrasound reports.

Never crashes the upload pipeline: on any OCR failure we return an empty
string so the caller can fall back to a graceful "no text extracted" message.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_text(file_path: str | Path) -> str:
    """Extract raw text from a PDF or image file."""
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _ocr_pdf(path)
    return _ocr_image(str(path))


def _ocr_image(image_path: str) -> str:
    try:
        from paddleocr import PaddleOCR
        ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        result = ocr.ocr(image_path, cls=True)
        if not result or not result[0]:
            return ""
        lines = []
        for line in result[0]:
            if line and len(line) >= 2 and line[1]:
                text, confidence = line[1][0], line[1][1]
                if confidence > 0.5:
                    lines.append(text)
        return "\n".join(lines)
    except Exception as e:
        logger.warning("PaddleOCR failed for %s: %s — returning empty", image_path, e)
        return ""


def _ocr_pdf(pdf_path: Path) -> str:
    """Convert PDF pages to images and OCR each one."""
    try:
        from pdf2image import convert_from_path
        import tempfile
        pages = convert_from_path(str(pdf_path), dpi=200)
        all_text = []
        with tempfile.TemporaryDirectory() as tmpdir:
            for i, page in enumerate(pages):
                img_path = os.path.join(tmpdir, f"page_{i}.png")
                page.save(img_path, "PNG")
                all_text.append(_ocr_image(img_path))
        return "\n\n".join(all_text)
    except ImportError:
        logger.warning("pdf2image not installed; treating PDF as image directly")
        return _ocr_image(str(pdf_path))
    except Exception as e:
        logger.warning("PDF OCR failed for %s: %s", pdf_path, e)
        return ""
