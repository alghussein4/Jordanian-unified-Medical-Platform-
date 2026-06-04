# Ultrasound segmentation weights

The EchoCare ultrasound module (`apps/ultrasound`) loads a trained
**MONAI SwinUNETR** checkpoint from this directory.

## How to enable segmentation

1. Place a checkpoint file here named:

   ```
   models/echocare_pretrained.pt
   ```

   (or set `RECORDS_ULTRASOUND_WEIGHTS` to any path you prefer).

2. If your checkpoint's encoder was trained with a non-default feature size, set
   `RECORDS_ULTRASOUND_FEATURE_SIZE` to match it (default `48`).

3. Restart the Django API. The Ultrasound page activates automatically and
   `GET /api/v1/ultrasound/health/` reports `"status": "ready"`.

Until a checkpoint is present, the feature is fully built but deliberately shows
a **"model not loaded"** state — it never renders random/fabricated output.

## What kind of checkpoint?

- You must provide a **full fine-tuned SwinUNETR** segmentation checkpoint
  (encoder + decoder + output head, trained on labelled kidney/liver ultrasound).
  Only this produces meaningful masks.
- An **EchoCare encoder-only** foundation checkpoint is **rejected**: it leaves
  the decoder randomly initialised, which would yield fabricated blobs. The
  loader requires a checkpoint to populate at least ~90% of the network before
  it enables inference; an encoder-only file falls below that and segmentation
  stays in the "model not loaded" state. Fine-tune it for kidney/liver
  segmentation first, then drop the resulting full checkpoint here.

## Notes

- Checkpoints are git-ignored (`models/*.pt`) — they are large binaries and must
  not be committed. Upload them directly to the server / Railway volume.
- Inference runs **on-device**; uploaded images never leave the server.
