"""Tesseract-based text extraction for kidney/liver ultrasound reports.

Never crashes the upload pipeline: on any OCR failure we return an empty
string so the caller can fall back to a graceful "no text extracted" message.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_text(file_path: str | Path) -> str:
    """Extract raw text from a PDF or image file.

    Contract: always returns a string, never raises. On any failure
    (bad path, unreadable file, OCR crash) returns "" and logs a warning.
    """
    try:
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            return _ocr_pdf(path)
        return _ocr_image(str(path))
    except Exception as e:
        logger.warning("extract_text failed for %r: %s — returning empty", file_path, e)
        return ""


def _ocr_image(image_path: str) -> str:
    try:
        import pytesseract
        from PIL import Image
        with Image.open(image_path) as img:
            text = pytesseract.image_to_string(img, lang="eng")
        return text.strip()
    except Exception as e:
        logger.warning("Tesseract failed for %s: %s — returning empty", image_path, e)
        return ""


def _ocr_pdf(pdf_path: Path) -> str:
    """Convert PDF pages to images and OCR each one."""
    try:
        from pdf2image import convert_from_path
        pages = convert_from_path(str(pdf_path), dpi=200)
        all_text = []
        with tempfile.TemporaryDirectory() as tmpdir:
            for i, page in enumerate(pages):
                img_path = os.path.join(tmpdir, f"page_{i}.png")
                page.save(img_path, "PNG")
                all_text.append(_ocr_image(img_path))
        return "\n\n".join(t for t in all_text if t)
    except ImportError:
        logger.warning("pdf2image not installed; treating PDF as image directly")
        return _ocr_image(str(pdf_path))
    except Exception as e:
        logger.warning("PDF OCR failed for %s: %s", pdf_path, e)
        return ""
