"""HTTP layer: validate input, enforce limits, map errors. No conversion logic lives here.

Run: uv run uvicorn --app-dir apps/api app.main:app --host 127.0.0.1 --port 8000
"""

import json
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core import netguard, tokens
from app.core.detect import detect_format
from app.core.errors import ConversionError
from app.core.isolation import parse_isolated
from app.core.model import Document
from app.core.render import RenderRequest, RenderResult, render

MB = 1024 * 1024
MAX_UPLOAD_BYTES = int(os.environ.get("CONTEXTMD_MAX_UPLOAD_MB", "20")) * MB
MAX_RENDER_REQUEST_BYTES = int(os.environ.get("CONTEXTMD_MAX_RENDER_MB", "64")) * MB
MAX_OUTPUT_BYTES = int(os.environ.get("CONTEXTMD_MAX_OUTPUT_MB", "50")) * MB
MULTIPART_OVERHEAD = 64 * 1024  # form boundaries and part headers around the file
CHUNK = MB
ALLOWED_HOSTS = set(os.environ.get("CONTEXTMD_ALLOWED_HOSTS", "127.0.0.1,localhost,[::1]").split(","))
ALLOWED_ORIGINS = set(os.environ.get(
    "CONTEXTMD_ALLOWED_ORIGINS",
    "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173").split(","))

netguard.install_if_requested()

api = FastAPI(title="ContextMD API", version="0.1.0")


@api.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"  # document text must not linger in caches
    return response


@api.exception_handler(ConversionError)
async def conversion_error(_request, exc: ConversionError):
    return JSONResponse(exc.to_dict(), status_code=exc.status)


@api.exception_handler(RequestValidationError)
async def invalid_request(_request, exc: RequestValidationError):
    # Keep it short and free of document text: report where, not what.
    where = sorted({".".join(str(p) for p in e["loc"][:3]) for e in exc.errors()})[:5]
    return JSONResponse({"error": {"code": "INVALID_REQUEST", "message": "The request was not valid.",
                                   "action": f"Check: {', '.join(where)}"}}, status_code=422)


@api.exception_handler(Exception)
async def unexpected(_request, exc: Exception):
    print(f"contextmd: unexpected {type(exc).__name__}", file=sys.stderr)  # type only: no text, no file name
    return JSONResponse({"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong on the local service.",
                                   "action": "Try again. If it keeps happening, restart it with make dev."}},
                        status_code=500, headers={"Cache-Control": "no-store"})


def safe_display_name(filename: str | None) -> str:
    name = Path(filename or "").name
    name = "".join(ch for ch in unicodedata.normalize("NFC", name) if unicodedata.category(ch)[0] != "C")
    name = re.sub(r"\s+", " ", name).strip()
    return name[:120] or "document"


async def _save_upload(upload: UploadFile, directory: Path) -> Path:
    """Copy to a generated temp name, counting real bytes (the outer guard already capped the request)."""
    path = directory / "upload.bin"
    size = 0
    with open(path, "wb") as out:
        while chunk := await upload.read(CHUNK):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise _too_large()
            out.write(chunk)
    if size == 0:
        raise ConversionError(422, "FILE_EMPTY", "The file is empty.", "Choose a different file.")
    return path


def _too_large() -> ConversionError:
    return ConversionError(413, "FILE_TOO_LARGE", f"The file is larger than {MAX_UPLOAD_BYTES // MB} MiB.",
                           "Split the document or export a smaller version.")


def _checked_output(result: RenderResult) -> RenderResult:
    if result.counts.utf8_bytes > MAX_OUTPUT_BYTES:
        raise ConversionError(413, "OUTPUT_TOO_LARGE", f"The Markdown would be larger than {MAX_OUTPUT_BYTES // MB} MiB.",
                              "Leave out sections or pages, or split the document.")
    return result


@api.get("/api/health")
def health():
    return {"status": "ok", "tokenizer": {"encoding": tokens.ENCODING, "available": tokens.available()}}


@api.post("/api/convert")
async def convert(file: UploadFile):
    with tempfile.TemporaryDirectory(prefix="contextmd-") as tmp:
        path = await _save_upload(file, Path(tmp))
        fmt = detect_format(path)
        # The parse runs in a child process with a time limit; this thread only waits for it.
        document = await run_in_threadpool(parse_isolated, fmt, path, safe_display_name(file.filename))
    result = _checked_output(render(document))
    return {"document": document.model_dump(mode="json"), "render": result.model_dump(mode="json")}


@api.post("/api/render", response_model=RenderResult)
def render_route(request: RenderRequest):
    return _checked_output(
        render(request.document, request.excluded, request.excluded_pages, request.approved_cleanup, request.budget))


# ── Outer guard: runs before FastAPI reads any of the request ───────────────

def _error_body(code: str, message: str, action: str) -> bytes:
    return json.dumps({"error": {"code": code, "message": message, "action": action}}).encode()


async def _respond(send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def _hostname(host: str) -> str:
    """'127.0.0.1:8000' -> '127.0.0.1'; '[::1]:8000' -> '[::1]'."""
    return host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]


class Guard:
    """Host and Origin checks plus request size limits, applied to the raw ASGI stream.

    FastAPI parses a multipart upload completely (into its own temporary file)
    before the route runs, so a size check inside the route is too late. Here
    the bytes are counted as they arrive, and the request is refused as soon as
    it passes the limit.
    """

    def __init__(self, inner):
        self.inner = inner

    @staticmethod
    def _limit(path: str) -> int:
        if path == "/api/convert":
            return MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD
        if path == "/api/render":
            return MAX_RENDER_REQUEST_BYTES
        return 64 * 1024

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        headers = {k.lower(): v for k, v in scope["headers"]}
        if _hostname(headers.get(b"host", b"").decode("latin-1")) not in ALLOWED_HOSTS:  # blocks DNS-rebinding pages that point a public name at 127.0.0.1
            return await _respond(send, 400, _error_body("HOST_NOT_ALLOWED", "This service only answers local requests.",
                                                         "Open the app at http://127.0.0.1:5173."))
        origin = headers.get(b"origin")
        if origin is not None and origin.decode("latin-1") not in ALLOWED_ORIGINS:
            # Another website open in the browser must not be able to post files here.
            return await _respond(send, 403, _error_body("ORIGIN_NOT_ALLOWED", "Requests from other websites are refused.",
                                                         "Use the ContextMD page itself."))
        limit = self._limit(scope["path"])
        too_large = _error_body("REQUEST_TOO_LARGE", "The request is larger than this service accepts.",
                                f"The limit is {limit // MB} MiB for this action." if limit >= MB else "Send a smaller request.")
        if scope["path"] == "/api/convert":
            too_large = json.dumps(_too_large().to_dict()).encode()
        declared = headers.get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            return await _respond(send, 413, too_large)

        received = 0
        responded = False

        async def counted_receive():
            nonlocal received, responded
            if responded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    await _respond(send, 413, too_large)
                    responded = True
                    return {"type": "http.disconnect"}  # the inner app stops reading
            return message

        async def guarded_send(message):
            if not responded:
                await send(message)

        try:
            await self.inner(scope, counted_receive, guarded_send)
        except Exception:
            if not responded:
                raise


app = Guard(api)

__all__ = ["app", "api", "Document"]
