"""One-time script to pre-cache the MedSAM model weights.

Run:   python models/download_medsam.py

Downloads the MedSAM ViT-B model (~375MB) from HuggingFace into the local
``transformers`` cache so the first segmentation request is instant. MedSAM
(Bo Wang lab) is Apache-2.0 licensed and ships a complete encoder + decoder, so
segmentation works as soon as the weights are cached.

On Railway, run this once during build/deploy (or rely on the lazy first-request
download). Weights are never committed to git.
"""
import os

REPO = os.environ.get("RECORDS_ULTRASOUND_MODEL", "wanglab/medsam-vit-base")


def main() -> None:
    print(f"Pre-caching MedSAM model '{REPO}' (~375MB) ...")
    try:
        from huggingface_hub import snapshot_download

        path = snapshot_download(repo_id=REPO, token=os.environ.get("HF_TOKEN"))
        print(f"Done. Cached at: {path}")
    except Exception as e:  # noqa: BLE001
        print(f"Download failed: {e}")
        print(f"Model page: https://huggingface.co/{REPO}")


if __name__ == "__main__":
    main()
