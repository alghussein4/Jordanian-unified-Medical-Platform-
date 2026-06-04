"""EchoCare ultrasound organ-segmentation engine for JUMP.

Architecture: MONAI SwinUNETR (Swin-Transformer encoder + UNETR decoder).

This runs **entirely on-device** — the uploaded ultrasound image never leaves the
server, which is why this path is safe to use even though external PHI processing
is disabled platform-wide.

Honesty / no-fake-data contract
-------------------------------
A randomly-initialised network produces meaningless (random) masks. JUMP never
shows fabricated clinical output, so this engine *refuses* to segment unless a
real checkpoint has been loaded:

* ``weights_available()`` reports whether a checkpoint file is present on disk.
* ``run_segmentation()`` raises :class:`ModelNotLoaded` when no usable weights
  were loaded, and the API surfaces a clear "model not loaded" state instead of
  rendering random blobs.

Drop a trained SwinUNETR checkpoint at ``RECORDS_ULTRASOUND_WEIGHTS`` (default
``<backend>/models/echocare_pretrained.pt``) and segmentation activates
automatically — no code change required.

The checkpoint must be a *full* fine-tuned SwinUNETR state dict (encoder +
decoder + output head). Encoder-only foundation checkpoints leave the decoder
randomly initialised and would produce meaningless masks, so they are rejected:
``get_model()`` only enables inference when the checkpoint populates at least
``_MIN_COVERAGE`` of the network. This keeps the no-fabricated-output contract.

Configuration (env)
-------------------
* ``RECORDS_ULTRASOUND_WEIGHTS``     — path to the ``.pt`` checkpoint.
* ``RECORDS_ULTRASOUND_FEATURE_SIZE``— SwinUNETR feature size (default 48).
                                       Must match the checkpoint's encoder dims.
"""
from __future__ import annotations

import base64
import io
import logging
import os

logger = logging.getLogger(__name__)

# JUMP is kidney + liver only.
ORGAN_LABELS = {0: "background", 1: "kidney", 2: "liver"}
ORGAN_COLORS = {
    0: [0, 0, 0, 0],          # transparent
    1: [239, 83, 80, 175],    # red   — kidney
    2: [102, 187, 106, 175],  # green — liver
}

_IMG_SIZE = 256
_MEAN = [0.485, 0.456, 0.406]
_STD = [0.229, 0.224, 0.225]

# Fraction of the network that a checkpoint must populate before we trust it to
# produce real (non-fabricated) masks. A full fine-tuned SwinUNETR covers ~100%;
# an encoder-only foundation checkpoint covers far less and is rejected.
_MIN_COVERAGE = 0.90

# Reject decompression-bomb / absurdly large inputs before we decode pixels.
_MAX_PIXELS = 50_000_000  # 50 MP

_model = None          # cached torch model (only set once weights load)
_weights_loaded = False


class ModelNotLoaded(Exception):
    """Raised when no usable segmentation checkpoint is available."""


def _weights_path() -> str:
    env = os.environ.get("RECORDS_ULTRASOUND_WEIGHTS")
    if env:
        return env
    # <backend>/models/echocare_pretrained.pt
    backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.path.join(backend_root, "models", "echocare_pretrained.pt")


def weights_available() -> bool:
    return os.path.exists(_weights_path())


def _feature_size() -> int:
    try:
        return int(os.environ.get("RECORDS_ULTRASOUND_FEATURE_SIZE", "48"))
    except ValueError:
        return 48


def _get_device():
    import torch

    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def device_str() -> str:
    return str(_get_device())


def get_model():
    """Build the network and load weights. Returns the model or ``None`` if no
    usable checkpoint exists (in which case nothing is cached)."""
    global _model, _weights_loaded
    if _model is not None:
        return _model

    path = _weights_path()
    if not os.path.exists(path):
        logger.info("EchoCare weights not found at %s — segmentation disabled.", path)
        return None

    import torch
    from monai.networks.nets.swin_unetr import SwinUNETR

    model = SwinUNETR(
        img_size=(_IMG_SIZE, _IMG_SIZE),
        in_channels=3,
        out_channels=len(ORGAN_LABELS),
        feature_size=_feature_size(),
        spatial_dims=2,
        use_checkpoint=False,
    )

    try:
        state = torch.load(path, map_location="cpu")
        if isinstance(state, dict) and "state_dict" in state:
            state = state["state_dict"]
        state = {k.replace("module.", ""): v for k, v in state.items() if "mask_token" not in k}

        # Honesty gate: only a FULL fine-tuned checkpoint (encoder + decoder/head)
        # produces meaningful masks. An encoder-only foundation checkpoint leaves
        # the decoder randomly initialised, which would yield fabricated blobs —
        # exactly what JUMP must never show. We therefore require the checkpoint to
        # cover almost the entire SwinUNETR (including the output head) before we
        # enable inference; otherwise we treat the model as not loaded.
        model_keys = set(model.state_dict().keys())
        missing, unexpected = model.load_state_dict(state, strict=False)
        matched = len(model_keys) - len(missing)
        coverage = matched / len(model_keys) if model_keys else 0.0
        logger.info(
            "EchoCare load: matched=%d/%d (%.1f%%) missing=%d unexpected=%d",
            matched, len(model_keys), coverage * 100, len(missing), len(unexpected),
        )

        if coverage < _MIN_COVERAGE:
            logger.warning(
                "EchoCare checkpoint covers only %.1f%% of the network (need >= %.0f%%) "
                "— likely an encoder-only or mismatched checkpoint. A full fine-tuned "
                "SwinUNETR checkpoint is required; segmentation stays disabled to avoid "
                "fabricated output.",
                coverage * 100, _MIN_COVERAGE * 100,
            )
            return None
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load EchoCare weights (%s). Segmentation disabled.", e)
        return None

    model.eval().to(_get_device())
    _model = model
    _weights_loaded = True
    return model


def _open_validated(image_bytes: bytes):
    """Open an image, rejecting decompression bombs before decoding pixels."""
    from PIL import Image

    img = Image.open(io.BytesIO(image_bytes))
    w, h = img.size
    if w * h > _MAX_PIXELS:
        raise ValueError("Image is too large to process.")
    return img


def _preprocess(image_bytes: bytes):
    import numpy as np
    import torch
    from PIL import Image

    img = _open_validated(image_bytes).convert("RGB").resize(
        (_IMG_SIZE, _IMG_SIZE), Image.LANCZOS
    )
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - np.array(_MEAN, dtype=np.float32)) / np.array(_STD, dtype=np.float32)
    return torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0).float().to(_get_device())


def _to_b64_png(pil_img) -> str:
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def run_segmentation(image_bytes: bytes) -> dict:
    """Segment kidney/liver in an ultrasound image.

    Raises :class:`ModelNotLoaded` when no usable checkpoint is present, so the
    caller can show an informative state rather than fabricated output.
    """
    import numpy as np
    import torch
    from PIL import Image

    model = get_model()
    if model is None:
        raise ModelNotLoaded(
            "No segmentation checkpoint is loaded. Place a trained SwinUNETR "
            "checkpoint at the configured weights path to enable analysis."
        )

    tensor = _preprocess(image_bytes)
    with torch.no_grad():
        logits = model(tensor)
        probs = torch.softmax(logits, dim=1)
        mask = torch.argmax(probs, dim=1).squeeze(0).cpu().numpy()
        conf = probs.squeeze(0).max(0).values.cpu().numpy()

    overlay = np.zeros((_IMG_SIZE, _IMG_SIZE, 4), dtype=np.uint8)
    for lid, color in ORGAN_COLORS.items():
        overlay[mask == lid] = color

    stats = {}
    total = mask.size
    for lid, name in ORGAN_LABELS.items():
        if name == "background":
            continue
        px = int(np.sum(mask == lid))
        avg_conf = float(conf[mask == lid].mean()) if px > 0 else 0.0
        stats[name] = {
            "detected": bool(px > 50),
            "coverage_pct": round(px / total * 100, 2),
            "confidence": round(avg_conf, 3),
            "pixel_count": px,
        }

    orig = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((_IMG_SIZE, _IMG_SIZE))

    return {
        "status": "ok",
        "original_image": _to_b64_png(orig),
        "segmentation_overlay": _to_b64_png(Image.fromarray(overlay, "RGBA")),
        "organ_stats": stats,
        "model": "EchoCare (SwinUNETR)",
        "device": device_str(),
    }
