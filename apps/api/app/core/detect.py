"""Decide what a file really is from its bytes, and check Word archives before opening them.

The file name and the browser's content type are never trusted (D9).
"""

import os
import zipfile
from pathlib import Path

from app.core.errors import ConversionError

CFB_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")  # the container used by Word 97 files and encrypted .docx
MAX_DOCX_EXPANDED = int(os.environ.get("CONTEXTMD_MAX_DOCX_EXPANDED_MB", "100")) * 1024 * 1024
MAX_DOCX_ENTRIES = 2_000
REQUIRED_DOCX_PARTS = {"[Content_Types].xml", "word/document.xml"}


def _cfb_kind(path: Path) -> str:
    data = path.read_bytes()[:2 * 1024 * 1024]
    if "EncryptionInfo".encode("utf-16-le") in data:
        return "encrypted_docx"
    if "WordDocument".encode("utf-16-le") in data:
        return "legacy_doc"
    return "unknown"


def check_docx_archive(path: Path) -> None:
    """Inspect the ZIP directory only: no extraction, no writing to disk."""
    try:
        with zipfile.ZipFile(path) as z:
            entries = z.infolist()
    except (zipfile.BadZipFile, OSError):
        raise ConversionError(422, "DOCX_MALFORMED", "This file could not be read as a Word document.",
                              "Check that it opens in Word, or save it again as .docx.") from None
    if len(entries) > MAX_DOCX_ENTRIES:
        raise ConversionError(422, "DOCX_TOO_COMPLEX", "This Word file contains too many parts.",
                              "Save a simplified copy and try again.")
    names = set()
    expanded = 0
    for e in entries:
        name = e.filename
        if name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/") or ":" in name:
            raise ConversionError(422, "DOCX_MALFORMED", "This Word file has an unsafe internal path.",
                                  "Save the document again from Word.")
        if e.flag_bits & 0x1:
            raise ConversionError(422, "DOCX_ENCRYPTED", "This Word file is password-protected.",
                                  "Remove the password in Word (File > Info > Protect Document) and try again.")
        expanded += e.file_size
        names.add(name)
    if expanded > MAX_DOCX_EXPANDED:
        raise ConversionError(413, "DOCX_TOO_LARGE",
                              f"This Word file expands to more than {MAX_DOCX_EXPANDED // (1024 * 1024)} MiB.",
                              "Remove large images or split the document.")
    if not REQUIRED_DOCX_PARTS <= names:
        raise ConversionError(415, "UNSUPPORTED_FORMAT", "This ZIP file is not a Word document.",
                              "Choose a PDF or a .docx file.")


def detect_format(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        check_docx_archive(path)
        return "docx"
    if head == CFB_MAGIC:
        kind = _cfb_kind(path)
        if kind == "encrypted_docx":
            raise ConversionError(422, "DOCX_ENCRYPTED", "This Word file is password-protected.",
                                  "Remove the password in Word (File > Info > Protect Document) and try again.")
        if kind == "legacy_doc":
            raise ConversionError(415, "LEGACY_DOC", "Older Word files (.doc) are not supported.",
                                  "Open it in Word or LibreOffice and choose File > Save As > Word Document (.docx).")
    raise ConversionError(415, "UNSUPPORTED_FORMAT", "Only PDF and Word (.docx) files are supported.",
                          "Choose a PDF or a .docx file.")
