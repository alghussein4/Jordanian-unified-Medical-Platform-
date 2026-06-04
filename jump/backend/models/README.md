# Ultrasound segmentation weights

The ultrasound module (`apps/ultrasound`) loads **MedSAM** via HuggingFace
`transformers` (`SamModel`/`SamProcessor`) from `wanglab/medsam-vit-base`
(Apache-2.0) — a SAM ViT-B fine-tuned on ~1.5M medical image/mask pairs. The
checkpoint ships a complete encoder + decoder, so it produces real masks out of
the box — no fine-tuning required.

## How to enable segmentation

The model auto-downloads (~375MB) from HuggingFace on first use and is cached
locally. To pre-cache it (recommended on the server / Railway so the first
request is instant):

```
python models/download_medsam.py
```

Override the source with env vars if needed:

- `RECORDS_ULTRASOUND_MODEL` — HuggingFace repo id (default
  `wanglab/medsam-vit-base`).
- `RECORDS_ULTRASOUND_WEIGHTS` — path to a locally-saved model directory; used in
  preference to the repo id when it exists.

Once the model loads, the Ultrasound page activates automatically and
`GET /api/v1/ultrasound/health/` reports `"status": "ready"`.

If the model cannot be loaded (e.g. no network access), the feature deliberately
shows a **"model not loaded"** state — it never renders random/fabricated output.

## How organs are located

MedSAM is a *promptable* segmenter — it segments whatever structure is inside a
given bounding box. JUMP has no separate organ detector, so it prompts MedSAM
with fixed anatomical box priors (standard abdominal ultrasound orientation) for
**kidney and liver only**. The masks are real segmentations of the image; the
organ *label* is a position-based heuristic. Output is decision support only, not
a diagnostic device. Reported confidence is the model's actual predicted IoU for
each mask — never a synthetic value.

## Notes

- Checkpoints are git-ignored (`models/*.pth`) — they are large binaries and must
  not be committed. Run `download_medsam.py` on the server / Railway volume.
- Inference runs **on-device**; uploaded images never leave the server.
