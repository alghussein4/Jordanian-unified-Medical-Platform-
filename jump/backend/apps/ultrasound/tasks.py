"""Celery task for ultrasound segmentation.

MedSAM (ViT-B) inference is CPU-heavy and can take minutes without a GPU, so it
runs in a worker rather than blocking the HTTP request. The view enqueues this
task and the client polls for the result.
"""
import base64
import logging

from celery import shared_task

from .echocare import ModelNotLoaded, device_str, run_segmentation

logger = logging.getLogger(__name__)

MODEL_NAME = "MedSAM (ViT-B)"


@shared_task(name="ultrasound.segment")
def segment_task(image_b64, organ_type="general", patient_name="", owner_id=None):
    """Run segmentation on base64-encoded image bytes; returns a result dict.

    The dict always carries ``_owner_id`` so the result endpoint can scope reads
    to the user who submitted the job (the result view strips it before sending).
    """
    image_bytes = base64.b64decode(image_b64)
    try:
        payload = run_segmentation(image_bytes)
    except ModelNotLoaded as e:
        # Not an error — the feature is built but the model could not be loaded.
        # We never fabricate output, so report a clear state instead.
        payload = {
            "status": "model_not_loaded",
            "message": str(e),
            "model": MODEL_NAME,
            "device": device_str(),
        }
    except Exception as e:  # noqa: BLE001
        logger.error("Ultrasound segmentation error: %s", e, exc_info=True)
        payload = {"status": "error", "error": "Segmentation failed."}

    payload["organ_type"] = organ_type
    payload["patient_name"] = patient_name
    payload["_owner_id"] = owner_id
    return payload
