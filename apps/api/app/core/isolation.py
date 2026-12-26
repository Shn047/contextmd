"""Run each parse in a separate process that can be stopped.

Why a process, not a thread: a thread stuck inside a C extension or a huge
loop cannot be cancelled in Python. A process can be killed at the time limit,
and its memory is returned to the system when it ends.

The parent owns the temporary file and removes it whatever happens; the child
only reads it and sends back the document as plain data, which the parent
validates again before use.
"""

import multiprocessing as mp
import os
import sys
import threading
from pathlib import Path

from app.core.errors import ConversionError
from app.core.model import Document

PARSE_TIMEOUT_S = float(os.environ.get("CONTEXTMD_PARSE_TIMEOUT_S", "60"))
MEMORY_LIMIT_MB = int(os.environ.get("CONTEXTMD_PARSE_MEMORY_MB", "2048"))
_slots = threading.BoundedSemaphore(int(os.environ.get("CONTEXTMD_MAX_PARALLEL", "2")))
_spawn = mp.get_context("spawn")  # a clean interpreter: nothing inherited from the server process


def _limit_memory() -> None:
    try:
        import resource

        limit = MEMORY_LIMIT_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ImportError, ValueError, OSError):
        pass  # not supported on macOS or Windows (D25); the time limit still applies


def _child(conn, fmt: str, path: str, display_name: str) -> None:
    _limit_memory()
    try:
        from app.core import netguard

        netguard.install_if_requested()
        if fmt == "pdf":
            from app.parsers.pdf import parse_pdf as parse
        else:
            from app.parsers.docx import parse_docx as parse
        document = parse(Path(path), display_name)
        conn.send(("ok", document.model_dump(mode="json")))
    except ConversionError as e:
        conn.send(("error", (e.status, e.code, e.message, e.action)))
    except MemoryError:
        conn.send(("error", (413, "PARSE_OUT_OF_MEMORY", "This file needs too much memory to convert.",
                             "Split the document or export a simpler version.")))
    except Exception as e:  # a parser bug or an unusual file: report the type only, never document text
        print(f"contextmd: parse failed with {type(e).__name__}", file=sys.stderr)
        conn.send(("error", (422, "PARSE_FAILED", "This file could not be converted.",
                             "Check that it opens normally, or export it again and retry.")))
    finally:
        conn.close()


def parse_isolated(fmt: str, path: Path, display_name: str) -> Document:
    with _slots:
        receive, send = _spawn.Pipe(duplex=False)
        process = _spawn.Process(target=_child, args=(send, fmt, str(path), display_name), daemon=True)
        process.start()
        send.close()  # only the child writes; EOF on our side then means the child has ended
        try:
            # Read before joining: a large result would otherwise block the child on a full pipe.
            if not receive.poll(PARSE_TIMEOUT_S):
                process.kill()
                raise ConversionError(504, "PARSE_TIMEOUT",
                                      f"Converting this file took longer than {PARSE_TIMEOUT_S:g} seconds.",
                                      "Split the document or export a simpler version.")
            try:
                kind, payload = receive.recv()
            except EOFError:
                raise ConversionError(422, "PARSE_FAILED", "The converter stopped unexpectedly on this file.",
                                      "The file may be too large or damaged. Try a smaller or re-exported copy.") from None
        finally:
            receive.close()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join()
    if kind == "error":
        raise ConversionError(*payload)
    return Document.model_validate(payload)
