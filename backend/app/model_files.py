"""Downloads the search model. Vercel runs this while it builds the app:  python -m app.model_files

It needs no settings and no other package, because it also runs before the app is complete.
"""

import hashlib
import urllib.request
from pathlib import Path

ONLINE_FOLDER = Path(__file__).parents[1] / "model"

ADDRESS = "https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/resolve/aa8f8b060edb00e03bfdd08813a2949946c8ba55/"
# The fingerprints of the files that we tested. Any other file is refused.
FILES = {
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


def get_files(folder: Path) -> Path:
    """Download what is missing and return the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, fingerprint in FILES.items():
        file = folder / name
        if file.exists():
            continue
        with urllib.request.urlopen(ADDRESS + name, timeout=60) as reply:
            content = reply.read()
        if hashlib.sha256(content).hexdigest() != fingerprint:
            raise ValueError(f"{name} is not the file that we tested")
        # First under another name, so a half-written file is never used.
        part = file.with_suffix(".part")
        part.write_bytes(content)
        part.replace(file)
    return folder


if __name__ == "__main__":
    print("The search model is in", get_files(ONLINE_FOLDER))
