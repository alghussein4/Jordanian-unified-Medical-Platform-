"""Vision-LLM analysis for uploaded medical imaging.

The vision backend is *pluggable*. ``analyse_image`` dispatches to a provider
selected by the ``RECORDS_VISION_PROVIDER`` env var:

* ``anthropic`` (default) — Anthropic Claude via the configured AI gateway
  (base URL + API key read from environment variables).
* ``huggingface`` — a HuggingFace Inference-API model whose id is given by
  ``RECORDS_VISION_HF_MODEL``. This is the seam for plugging in a dedicated
  medical-imaging model once one is chosen; until the model id is set it raises
  VisionUnavailable with guidance rather than returning fabricated findings.

Whatever the provider, the model is a *general-purpose* vision model, not an
FDA / CE-marked radiology device — the frontend banner makes that explicit.

Flow:
1. The view passes the raw bytes + mime type of the uploaded image.
2. The selected provider analyses the image.
3. The result is parsed into a list of (title, description, severity,
   confidence) tuples that the view writes into ImagingFinding rows.
4. If anything fails (provider disabled, no env vars, network error, malformed
   output), we raise VisionUnavailable and the caller records no findings —
   the page still renders and never shows fabricated data.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
from typing import List, Tuple

logger = logging.getLogger(__name__)


class VisionUnavailable(Exception):
    """Raised when the vision model can't produce usable output."""


# JPEG, PNG, GIF, WEBP — the formats Claude accepts for image inputs.
_SUPPORTED_MIME = {
    "image/jpeg": "image/jpeg",
    "image/jpg":  "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "image/png":  "image/png",
    "image/gif":  "image/gif",
    "image/webp": "image/webp",
}

_SEVERITY_VALUES = {"critical", "warning", "info"}

_SYSTEM_PROMPT = (
    "You are an experienced radiologist preparing a structured report for an electronic "
    "medical record. You are reviewing a single still image from a CT, MRI, ultrasound or "
    "X-ray study. Reply ONLY with a JSON object, no prose, no markdown, no code fences. "
    "The JSON must match this exact schema:\n"
    "{\n"
    '  "modality": "CT" | "MRI" | "Ultrasound" | "X-ray" | "Unknown",\n'
    '  "body_region": short string (e.g. "Abdomen", "Chest", "Brain", "Pelvis"),\n'
    '  "findings": [\n'
    "    {\n"
    '      "title": short noun phrase, max 8 words,\n'
    '      "description": 1-2 sentence radiologist-style description,\n'
    '      "severity": "critical" | "warning" | "info",\n'
    '      "confidence": float 0.0-1.0\n'
    "    }\n"
    "  ]\n"
    "}\n"
    "Rules: 4-7 findings. Use 'critical' for findings suspicious for malignancy, acute "
    "haemorrhage, perforation, or other life-threatening pathology. Use 'warning' for "
    "abnormal but non-emergent findings. Use 'info' for normal observations and "
    "incidental notes. Confidence reflects how certain you are *from this single still "
    "image*. If the image is not interpretable as a medical scan, return one finding with "
    'severity "info", title "Image not interpretable" and a brief explanation.'
)


def _require_phi_processing_enabled():
    """Raise VisionUnavailable if the operator has not explicitly opted in to
    sending patient images to an external AI service.

    Set RECORDS_AI_PHI_PROCESSING_ENABLED=true in the environment to enable.
    """
    if os.environ.get("RECORDS_AI_PHI_PROCESSING_ENABLED", "").strip().lower() != "true":
        raise VisionUnavailable(
            "External AI processing of patient data is disabled. "
            "Set RECORDS_AI_PHI_PROCESSING_ENABLED=true to enable after "
            "confirming a data-processing agreement with the AI vendor."
        )


def _client():
    _require_phi_processing_enabled()
    base_url = os.environ.get("AI_INTEGRATIONS_ANTHROPIC_BASE_URL")
    api_key  = os.environ.get("AI_INTEGRATIONS_ANTHROPIC_API_KEY")
    if not base_url or not api_key:
        raise VisionUnavailable("Anthropic AI integration env vars not set")
    try:
        from anthropic import Anthropic
    except ImportError as e:
        raise VisionUnavailable(f"anthropic package not installed: {e}") from e
    return Anthropic(base_url=base_url, api_key=api_key)


def _normalise_mime(content_type: str | None, filename: str) -> str:
    if content_type:
        ct = content_type.lower().split(";")[0].strip()
        if ct in _SUPPORTED_MIME:
            return _SUPPORTED_MIME[ct]
    name = (filename or "").lower()
    if name.endswith(".png"):
        return "image/png"
    if name.endswith(".gif"):
        return "image/gif"
    if name.endswith(".webp"):
        return "image/webp"
    if name.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    raise VisionUnavailable(f"Unsupported image type: {content_type or filename}")


def _extract_json(text: str) -> dict:
    """Best-effort extraction of a JSON object from a model reply."""
    text = text.strip()
    # Strip ``` fences if the model added them despite our instructions.
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Find the first {...} block.
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise VisionUnavailable("Model reply did not contain a JSON object") from None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as e:
            raise VisionUnavailable(f"JSON parse failed: {e}") from e


def analyse_image(
    image_bytes: bytes,
    content_type: str | None,
    filename: str,
    model: str | None = None,
    max_findings: int = 7,
) -> Tuple[List[Tuple[str, str, str, float]], dict]:
    """Run vision analysis on an image using the configured provider.

    Returns (findings, meta) where:
      findings: list of (title, description, severity, confidence) tuples
      meta:     {"modality": str, "body_region": str, "model": str}

    The provider is selected by ``RECORDS_VISION_PROVIDER`` (default
    ``anthropic``). Raises VisionUnavailable on any failure — the caller records
    no findings rather than fabricating data.
    """
    if not image_bytes:
        raise VisionUnavailable("No image bytes provided")
    provider = os.environ.get("RECORDS_VISION_PROVIDER", "anthropic").strip().lower()
    if provider in ("anthropic", "claude", ""):
        return _analyse_with_anthropic(
            image_bytes, content_type, filename, model or "claude-sonnet-4-6", max_findings,
        )
    if provider in ("huggingface", "hf"):
        return _analyse_with_huggingface(
            image_bytes, content_type, filename, model, max_findings,
        )
    raise VisionUnavailable(
        f"Unknown vision provider '{provider}'. Set RECORDS_VISION_PROVIDER to "
        "'anthropic' or 'huggingface'."
    )


def _analyse_with_anthropic(  # pylint: disable=too-many-branches
    image_bytes: bytes,
    content_type: str | None,
    filename: str,
    model: str = "claude-sonnet-4-6",
    max_findings: int = 7,
) -> Tuple[List[Tuple[str, str, str, float]], dict]:
    """Vision analysis via Anthropic Claude. Raises VisionUnavailable on failure."""
    if len(image_bytes) > 8 * 1024 * 1024:  # Claude image limit guard
        raise VisionUnavailable("Image too large (>8MB) for vision analysis")

    mime = _normalise_mime(content_type, filename)
    b64  = base64.standard_b64encode(image_bytes).decode("ascii")

    client = _client()

    try:
        message = client.messages.create(
            model=model,
            max_tokens=1500,
            system=_SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": mime, "data": b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            "Please analyse this medical imaging study and return the "
                            "structured radiology report as specified."
                        ),
                    },
                ],
            }],
        )
    except Exception as e:
        logger.exception("Anthropic vision call failed")
        raise VisionUnavailable(f"Anthropic call failed: {e}") from e

    # Claude returns a list of content blocks; we want the first text block.
    text = ""
    for block in message.content:
        block_type = getattr(block, "type", None)
        if block_type == "text":
            text = block.text
            break
    if not text:
        raise VisionUnavailable("Model returned no text content")

    parsed = _extract_json(text)

    raw_findings = parsed.get("findings") or []
    if not isinstance(raw_findings, list) or not raw_findings:
        raise VisionUnavailable("Model returned no findings")

    cleaned: List[Tuple[str, str, str, float]] = []
    for f in raw_findings[:max_findings]:
        if not isinstance(f, dict):
            continue
        title = str(f.get("title") or "").strip()
        description = str(f.get("description") or "").strip()
        severity = str(f.get("severity") or "info").strip().lower()
        if severity not in _SEVERITY_VALUES:
            severity = "info"
        try:
            confidence = float(f.get("confidence", 0.7))
        except (TypeError, ValueError):
            confidence = 0.7
        confidence = max(0.0, min(1.0, confidence))
        if not title or not description:
            continue
        cleaned.append((title, description, severity, confidence))

    if not cleaned:
        raise VisionUnavailable("Findings list was empty after cleaning")

    meta = {
        "modality":    str(parsed.get("modality") or "").strip() or "Unknown",
        "body_region": str(parsed.get("body_region") or "").strip() or "Unknown",
        "model":       model,
    }
    return cleaned, meta


def _hf_payload_to_findings(payload, max_findings: int) -> List[Tuple[str, str, str, float]]:
    """Map common HuggingFace Inference-API output shapes to finding tuples.

    Handles image-classification (``[{label, score}, …]``) and image-to-text /
    captioning (``[{generated_text}]`` or ``{generated_text}``) responses. Every
    finding is recorded as ``info`` severity — a general model's label/caption is
    not a clinical severity assessment.
    """
    out: List[Tuple[str, str, str, float]] = []
    items = payload if isinstance(payload, list) else [payload]
    for item in items[:max_findings]:
        if not isinstance(item, dict):
            continue
        if "generated_text" in item:
            text = str(item.get("generated_text") or "").strip()
            if text:
                out.append(("Model description", text, "info", 0.6))
        elif "label" in item:
            label = str(item.get("label") or "").strip()
            try:
                score = float(item.get("score", 0.5))
            except (TypeError, ValueError):
                score = 0.5
            score = max(0.0, min(1.0, score))
            if label:
                out.append((label, f"Model-assigned label (score {score:.2f}).", "info", score))
    return [f for f in out if f[0] and f[1]]


def _analyse_with_huggingface(
    image_bytes: bytes,
    content_type: str | None,
    filename: str,  # pylint: disable=unused-argument
    model: str | None,
    max_findings: int,
) -> Tuple[List[Tuple[str, str, str, float]], dict]:
    """Vision analysis via a configurable HuggingFace Inference-API model.

    This is the pluggable seam for a dedicated medical-imaging model. The model
    id must be provided (via the ``model`` arg or ``RECORDS_VISION_HF_MODEL``);
    until then we raise VisionUnavailable rather than guessing.
    """
    _require_phi_processing_enabled()
    model_id = (model or os.environ.get("RECORDS_VISION_HF_MODEL", "")).strip()
    if not model_id:
        raise VisionUnavailable(
            "HuggingFace vision provider selected but RECORDS_VISION_HF_MODEL is "
            "not set. Set it to your chosen medical-imaging model id."
        )
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise VisionUnavailable("HF_TOKEN not set for HuggingFace vision provider.")
    if len(image_bytes) > 8 * 1024 * 1024:
        raise VisionUnavailable("Image too large (>8MB) for vision analysis")

    try:
        import requests
    except ImportError as e:
        raise VisionUnavailable(f"requests package not installed: {e}") from e

    try:
        resp = requests.post(
            f"https://api-inference.huggingface.co/models/{model_id}",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": content_type or "application/octet-stream",
            },
            data=image_bytes,
            timeout=60,
        )
    except Exception as e:  # noqa: BLE001 — network errors are expected failures
        logger.exception("HuggingFace vision call failed")
        raise VisionUnavailable(f"HuggingFace call failed: {e}") from e

    if resp.status_code != 200:
        raise VisionUnavailable(
            f"HuggingFace returned {resp.status_code}: {resp.text[:200]}"
        )
    try:
        payload = resp.json()
    except ValueError as e:
        raise VisionUnavailable(f"HuggingFace response was not JSON: {e}") from e

    findings = _hf_payload_to_findings(payload, max_findings)
    if not findings:
        raise VisionUnavailable("HuggingFace model returned no usable findings")

    meta = {"modality": "Unknown", "body_region": "Unknown", "model": model_id}
    return findings, meta
