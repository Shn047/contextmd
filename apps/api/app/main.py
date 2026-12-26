"""HTTP layer: validate input, enforce limits, map errors. No conversion logic lives here.

Run: uv run uvicorn --app-dir apps/api app.main:app --host 127.0.0.1 --port 8000
"""

import os
import re
import tempfile
import unicodedata
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import ConversionError
from app.core.model import Document
from app.core.render import RenderRequest, RenderResult, render
from app.parsers.pdf import parse_pdf

MAX_UPLOAD_BYTES = int(os.environ.get("CONTEXTMD_MAX_UPLOAD_MB", "20")) * 1024 * 1024
CHUNK = 1024 * 1024

app = FastAPI(title="ContextMD API", version="0.1.0")


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"  # document text must not linger in caches
    return response


@app.exception_handler(ConversionError)
async def conversion_error(_request, exc: ConversionError):
    return JSONResponse(exc.to_dict(), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, exc: RequestValidationError):
    # Keep it short and free of document text: report where, not what.
    where = sorted({".".join(str(p) for p in e["loc"][:3]) for e in exc.errors()})[:5]
    return JSONResponse({"error": {"code": "INVALID_REQUEST", "message": "The request was not valid.",
                                   "action": f"Check: {', '.join(where)}"}}, status_code=422)


def safe_display_name(filename: str | None) -> str:
    name = Path(filename or "").name
    name = "".join(ch for ch in unicodedata.normalize("NFC", name) if unicodedata.category(ch)[0] != "C")
    name = re.sub(r"\s+", " ", name).strip()
    return name[:120] or "document"


async def _save_upload(upload: UploadFile, directory: Path) -> Path:
    """Stream to a generated temp name, counting real bytes (never trust Content-Length)."""
    path = directory / "upload.bin"
    size = 0
    with open(path, "wb") as out:
        while chunk := await upload.read(CHUNK):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise ConversionError(413, "FILE_TOO_LARGE",
                                      f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB.",
                                      "Split the document or export a smaller version.")
            out.write(chunk)
    if size == 0:
        raise ConversionError(422, "FILE_EMPTY", "The file is empty.", "Choose a different file.")
    return path


def _detect_format(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF-"):
        return "pdf"
    raise ConversionError(415, "UNSUPPORTED_FORMAT", "Only PDF files are supported so far.",
                          "Choose a PDF file.")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/convert")
async def convert(file: UploadFile):
    with tempfile.TemporaryDirectory(prefix="contextmd-") as tmp:
        path = await _save_upload(file, Path(tmp))
        fmt = _detect_format(path)
        document = parse_pdf(path, safe_display_name(file.filename)) if fmt == "pdf" else None
    return {"document": document.model_dump(mode="json"), "render": render(document).model_dump(mode="json")}


@app.post("/api/render", response_model=RenderResult)
def render_route(request: RenderRequest):
    return render(request.document, request.excluded)


__all__ = ["app", "Document"]
