"""Token counting with one named encoding, never an estimate.

The vocabulary file is downloaded once, during setup:

    uv run python -m app.core.tokens          # (make tokenizer)

At conversion time the file is only read from the project's cache folder.
If it is missing, counting reports "unavailable" instead of reaching the
network or falling back to characters / 4.
"""

import hashlib
import os
import sys
from functools import lru_cache
from pathlib import Path

ENCODING = "cl100k_base"
# tiktoken's official source and checksum for cl100k_base (tiktoken_ext/openai_public.py).
_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"
_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"

CACHE_DIR = Path(os.environ.get("CONTEXTMD_CACHE_DIR", Path(__file__).resolve().parents[4] / ".cache")) / "tiktoken"
# tiktoken stores a download under sha1(url) in TIKTOKEN_CACHE_DIR and re-checks the hash on every load.
_CACHE_FILE = CACHE_DIR / hashlib.sha1(_URL.encode()).hexdigest()


def _cached_file_ok() -> bool:
    try:
        return hashlib.sha256(_CACHE_FILE.read_bytes()).hexdigest() == _SHA256
    except OSError:
        return False


@lru_cache(maxsize=1)
def _encoding():
    if not _cached_file_ok():
        return None  # checked first, so tiktoken never tries to download during a request
    os.environ["TIKTOKEN_CACHE_DIR"] = str(CACHE_DIR)
    import tiktoken

    return tiktoken.get_encoding(ENCODING)


def available() -> bool:
    return _encoding() is not None


def count(text: str) -> int | None:
    """Tokens in `text`, or None when the tokenizer is not installed.

    encode_ordinary treats strings such as "<|endoftext|>" as plain text, which
    is what they are in a document; the default encode() would raise on them.
    """
    enc = _encoding()
    return None if enc is None else len(enc.encode_ordinary(text))


def fetch() -> None:
    """Setup step: download through tiktoken (it verifies the checksum) into the project cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["TIKTOKEN_CACHE_DIR"] = str(CACHE_DIR)
    import tiktoken

    tiktoken.get_encoding(ENCODING)
    if not _cached_file_ok():
        sys.exit(f"tokenizer file missing or wrong checksum in {CACHE_DIR}")
    print(f"{ENCODING} ready in {CACHE_DIR}")


if __name__ == "__main__":
    fetch()
