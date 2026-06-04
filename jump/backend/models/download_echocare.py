"""Helper to fetch EchoCare pretrained weights.

Run from the backend directory:

    python models/download_echocare.py

The EchoCare foundation weights are an *encoder-only* checkpoint (~hundreds of
MB). They load into the SwinUNETR encoder but the decoder must still be
fine-tuned on a labelled kidney/liver ultrasound segmentation dataset before the
masks are clinically meaningful. See models/README.md.

Set RECORDS_ULTRASOUND_WEIGHTS to use a custom path, otherwise the engine looks
for models/echocare_pretrained.pt.
"""
import os
import sys
import urllib.request

# Public EchoCare project / checkpoint sources. The original distribution link
# is an authenticated SharePoint URL that cannot be fetched programmatically;
# set ECHOCARE_WEIGHTS_URL to a direct-download URL you control, or place the
# file manually at the destination below.
URL = os.environ.get("ECHOCARE_WEIGHTS_URL", "").strip()
DEST = os.environ.get(
    "RECORDS_ULTRASOUND_WEIGHTS",
    os.path.join(os.path.dirname(__file__), "echocare_pretrained.pt"),
)


def main() -> int:
    if not URL:
        print("No download URL configured.")
        print("Either:")
        print("  1) Set ECHOCARE_WEIGHTS_URL to a direct-download .pt link, or")
        print(f"  2) Download manually and place the file at: {DEST}")
        print("See the EchoCare repo: https://github.com/CAIR-HKISI/EchoCare")
        return 1

    print(f"Downloading EchoCare weights from {URL} ...")
    try:
        urllib.request.urlretrieve(URL, DEST)
        size_mb = os.path.getsize(DEST) / 1e6
        print(f"Done: {size_mb:.0f} MB saved to {DEST}")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"Download failed: {e}")
        print(f"Download manually and place the file at: {DEST}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
