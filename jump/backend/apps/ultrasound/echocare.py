"""Ultrasound organ-segmentation engine for JUMP.

Model: a Segment Anything (SAM) checkpoint loaded via HuggingFace
``transformers`` (``SamModel``/``SamProcessor``). Defaults to **SlimSAM**
(``Zigeng/SlimSAM-uniform-77``) — a heavily pruned SAM that segments in ~2s on
CPU, which is what keeps inference fast here. Set ``RECORDS_ULTRASOUND_MODEL`` to
``wanglab/medsam-vit-base`` to use MedSAM (a medical-fine-tuned ViT-B) instead:
it is more accurate on medical images but much slower on CPU (tens of seconds,
and far worse under concurrent load). License: Apache-2.0 for both.

Either checkpoint ships a complete encoder + decoder, so it produces real masks
out of the box (no fine-tuning required).

This runs **entirely on-device** — the uploaded ultrasound image never leaves the
server, which is why this path is safe even though external PHI processing is
disabled platform-wide. The model weights are fetched once from HuggingFace and
cached locally; inference happens on the server.

Honesty / no-fake-data contract
-------------------------------
* ``run_segmentation()`` raises :class:`ModelNotLoaded` when the model cannot be
  loaded (e.g. weights unavailable), so the API surfaces a clear "model not
  loaded" state instead of rendering anything fabricated.
* Reported ``confidence`` is the model's **actual** predicted IoU for each mask —
  never a synthetic/boosted value.

How organs are located
----------------------
MedSAM is a *promptable* segmenter: it segments whatever structure sits inside a
given bounding box. JUMP has no separate organ detector, so it prompts MedSAM
with fixed anatomical box priors (standard abdominal ultrasound orientation) for
kidney and liver. The masks are real segmentations of image content; the
organ *label* is a position-based heuristic, which is why output is decision
support only, not a diagnostic device.

Configuration (env)
-------------------
* ``RECORDS_ULTRASOUND_MODEL``   — HuggingFace repo id or local model directory
  (default ``Zigeng/SlimSAM-uniform-77``; set to ``wanglab/medsam-vit-base`` for
  the slower, medical-tuned MedSAM).
* ``RECORDS_ULTRASOUND_WEIGHTS`` — optional path to a locally-saved model dir;
  used in preference to the repo id when it exists.

JUMP is kidney + liver only — no other organs are segmented.
"""
from __future__ import annotations

import base64
import io
import logging
import os

logger = logging.getLogger(__name__)

_OUT_SIZE = 256    # overlay / preview resolution returned to the client

# Reject decompression-bomb / absurdly large inputs before we decode pixels.
_MAX_PIXELS = 50_000_000  # 50 MP

_REPO_DEFAULT = "Zigeng/SlimSAM-uniform-77"

# Friendly labels for the model ids we ship with, so the API reports honestly
# which engine actually produced a result.
_MODEL_LABELS = {
    "Zigeng/SlimSAM-uniform-77": "SlimSAM (pruned SAM)",
    "wanglab/medsam-vit-base": "MedSAM (ViT-B)",
}

# Anatomical bounding-box priors as [x1, y1, x2, y2] fractions of the image, for
# standard abdominal ultrasound orientation. Kidney + liver only.
ORGAN_BOXES = {
    "liver": [0.02, 0.02, 0.75, 0.70],
    "kidney": [0.10, 0.30, 0.90, 0.90],
}

# RGBA overlay colours (match the frontend organ legend).
ORGAN_COLORS = {
    "liver": [102, 187, 106, 160],   # green
    "kidney": [239, 83, 80, 160],    # red
}

_model = None       # cached MedSAM model (only set once it loads)
_processor = None   # cached SamProcessor


class ModelNotLoaded(Exception):
    """Raised when the segmentation model cannot be loaded."""


def _model_source() -> str:
    local = os.environ.get("RECORDS_ULTRASOUND_WEIGHTS")
    if local and os.path.exists(local):
        return local
    return os.environ.get("RECORDS_ULTRASOUND_MODEL", _REPO_DEFAULT)


def model_label() -> str:
    """Human-readable name of the segmentation engine actually in use."""
    return _MODEL_LABELS.get(_model_source(), _model_source())


def _get_device():
    import torch

    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def device_str() -> str:
    return str(_get_device())


def get_model():
    """Load MedSAM (and its processor) and cache them. Returns the model, or
    ``None`` if it cannot be loaded (in which case nothing is cached)."""
    global _model, _processor
    if _model is not None:
        return _model

    try:
        from transformers import SamModel, SamProcessor

        src = _model_source()
        processor = SamProcessor.from_pretrained(src)
        model = SamModel.from_pretrained(src).to(_get_device()).eval()
        _processor = processor
        _model = model
        logger.info("MedSAM loaded from %s on %s", src, device_str())
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load MedSAM (%s). Segmentation disabled.", e)
        return None

    return _model


def weights_available() -> bool:
    """Whether the model weights are present locally (cheap check — does not load
    the ~375MB model). True if a local weights dir is set, or the HuggingFace
    snapshot is already cached on disk."""
    local = os.environ.get("RECORDS_ULTRASOUND_WEIGHTS")
    if local and os.path.exists(local):
        return True
    try:
        from huggingface_hub import snapshot_download

        snapshot_download(
            os.environ.get("RECORDS_ULTRASOUND_MODEL", _REPO_DEFAULT),
            local_files_only=True,
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def _open_validated(image_bytes: bytes):
    """Open an image, rejecting decompression bombs before decoding pixels."""
    from PIL import Image

    img = Image.open(io.BytesIO(image_bytes))
    w, h = img.size
    if w * h > _MAX_PIXELS:
        raise ValueError("Image is too large to process.")
    return img


def _to_b64_png(pil_img) -> str:
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def run_segmentation(image_bytes: bytes) -> dict:
    """Segment kidney/liver in an ultrasound image with MedSAM.

    Raises :class:`ModelNotLoaded` when the model is unavailable, so the caller
    can show an informative state rather than fabricated output.
    """
    import numpy as np
    import torch
    from PIL import Image

    model = get_model()
    if model is None or _processor is None:
        raise ModelNotLoaded(
            "The segmentation model is not loaded. MedSAM weights could not be "
            "fetched; check network access or set RECORDS_ULTRASOUND_WEIGHTS."
        )

    pil = _open_validated(image_bytes).convert("RGB")
    width, height = pil.size

    organs = list(ORGAN_BOXES.keys())
    # input_boxes in original-image pixel coords: [batch=1, num_boxes, 4].
    boxes = [
        [
            ORGAN_BOXES[o][0] * width,
            ORGAN_BOXES[o][1] * height,
            ORGAN_BOXES[o][2] * width,
            ORGAN_BOXES[o][3] * height,
        ]
        for o in organs
    ]

    inputs = _processor(pil, input_boxes=[boxes], return_tensors="pt").to(_get_device())
    with torch.inference_mode():
        outputs = model(**inputs, multimask_output=False)

    masks = _processor.image_processor.post_process_masks(
        outputs.pred_masks.cpu(),
        inputs["original_sizes"].cpu(),
        inputs["reshaped_input_sizes"].cpu(),
    )[0]  # tensor [num_boxes, num_masks, H, W] (bool, original size)
    iou = outputs.iou_scores.cpu()  # [1, num_boxes, num_masks] — real confidence

    overlay = np.zeros((_OUT_SIZE, _OUT_SIZE, 4), dtype=np.uint8)
    stats = {}
    total = _OUT_SIZE * _OUT_SIZE
    for i, organ in enumerate(organs):
        mask = masks[i, 0].numpy().astype(np.uint8)
        mask256 = (
            np.asarray(
                Image.fromarray(mask * 255).resize((_OUT_SIZE, _OUT_SIZE), Image.NEAREST)
            )
            > 127
        )
        px = int(mask256.sum())
        color = ORGAN_COLORS[organ]
        for c in range(4):
            overlay[:, :, c][mask256] = color[c]
        stats[organ] = {
            "detected": bool(px > 100),
            "coverage_pct": round(px / total * 100, 2),
            "confidence": round(float(iou[0, i, 0]), 3),
            "pixel_count": px,
        }

    orig = pil.resize((_OUT_SIZE, _OUT_SIZE))
    return {
        "status": "ok",
        "original_image": _to_b64_png(orig),
        "segmentation_overlay": _to_b64_png(Image.fromarray(overlay, "RGBA")),
        "organ_stats": stats,
        "model": model_label(),
        "device": device_str(),
    }
