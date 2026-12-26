"""Compare ContextMD with plain PDF text extraction (pypdf) and Microsoft MarkItDown.

    make benchmark      # = uv run --group bench python -m benchmarks.run

Expected facts come from the fixture generator's input (tests/fixtures/generate.py),
never from any tool's output. Every tool's output is normalised the same way and
counted with the same tokenizer. Failures stay in the report.

Writes benchmarks/results/latest.json (all numbers) and latest.md (summary tables).
"""

import json
import os
import platform
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "apps" / "api"), str(ROOT)]

from app.core import netguard, tokens  # noqa: E402

netguard.install_if_requested()  # make benchmark sets CONTEXTMD_BLOCK_NETWORK=1: every tool runs offline
from app.core.detect import detect_format  # noqa: E402
from app.core.errors import ConversionError  # noqa: E402
from app.core.render import render  # noqa: E402
from app.parsers.docx import parse_docx  # noqa: E402
from app.parsers.pdf import parse_pdf  # noqa: E402
from tests.fixtures import generate as g  # noqa: E402

RUNS = 3
OUT = ROOT / "benchmarks" / "results"
FIX = g.OUT


# ── What each fixture should contain (all from the generator's input) ───────

def _cases() -> dict:
    r = g.REPORT
    table_cells = [c for row in r["table"] for c in row if c]
    basic = g.DOCX_BASIC
    sections = g.DOCX_SECTIONS
    return {
        "report.pdf": dict(
            kind="demo: running header, ruled table, scanned page",
            facts=[r["intro_heading"], *r["intro"], r["results_heading"], r["results_intro"], *table_cells,
                   r["results_after"], r["conclusion_heading"], r["conclusion"]],
            rows=r["table"], absent=["Weather in week six"], warnings={"POSSIBLE_SCAN"},
            headers=[g.REPORT_HEADER]),
        "simple.pdf": dict(kind="plain paragraphs", facts=g.SIMPLE_PARAGRAPHS),
        "repeated-body.pdf": dict(
            kind="same sentence in the body of every page",
            facts=[f"Week {n} notes describe the colony in plain words for the field team." for n in range(1, 5)],
            repeats={g.REPEATED_BODY: 4}, headers=["Field manual"]),
        "two-column.pdf": dict(kind="two columns, rows not aligned", facts=g.TWO_COLUMN_SENTENCES,
                               order=g.TWO_COLUMN_SENTENCES, warnings={"MULTI_COLUMN"}),
        "two-column-aligned.pdf": dict(kind="two columns, rows aligned", facts=g.TWO_COLUMN_SENTENCES,
                                       order=g.TWO_COLUMN_SENTENCES, warnings={"MULTI_COLUMN"}),
        "mixed.pdf": dict(kind="text plus a chart image", facts=[g.MIXED_TEXT], warnings={"IMAGES_NOT_EXTRACTED"}),
        "scanned.pdf": dict(kind="image-only pages", absent=["scanned letter"],
                            warnings={"POSSIBLE_SCAN", "NO_TEXT_RECOVERED"}),
        "blank.pdf": dict(kind="blank page", warnings={"BLANK_PAGE", "NO_TEXT_RECOVERED"}),
        "long.pdf": dict(kind="90 pages of text (timing)"),
        "encrypted.pdf": dict(kind="password-protected PDF", expect_failure=True),
        "basic.docx": dict(
            kind="Word: heading, table, lists, link, Thai and Chinese",
            facts=[basic["heading"], basic["before"], basic["after"], *basic["bullets"], *basic["numbered"],
                   f"See {basic['link_text']} for details.", basic["unicode"], basic["literal"],
                   *[c for row in basic["table"] for c in row if c]],
            rows=basic["table"]),
        "sections.docx": dict(
            kind="Word: repeated heading names",
            facts=[sections["title"], *[t for _, t in sections["sections"]],
                   *[c for row in sections["table"] for c in row if c]],
            rows=sections["table"]),
        "hard.docx": dict(
            kind="Word: merged and nested cells, tracked insertion, picture",
            facts=["Intro paragraph of the hard document.", "Closing paragraph of the hard document.",
                   "Merged header", "inner-x", "inner-y", "Before the insertion.", "Inserted by a reviewer."],
            absent=["Deleted by a reviewer."],
            warnings={"MERGED_CELLS", "NESTED_TABLE", "TRACKED_CHANGES", "IMAGES_NOT_EXTRACTED"}),
        "encrypted.docx": dict(kind="password-protected Word file", expect_failure=True),
        "legacy.doc": dict(kind="old binary Word (.doc)", expect_failure=True),
    }


# ── Tools ───────────────────────────────────────────────────────────────────

def _contextmd(path: Path, cleaned: bool):
    # Same steps as an upload: detect the format from the bytes, then parse (in-process here, for timing).
    parse = {"pdf": parse_pdf, "docx": parse_docx}[detect_format(path)]
    doc = parse(path, path.name)
    suggestions = [s.id for s in render(doc).suggestions] if cleaned else []
    return render(doc, approved_cleanup=suggestions).markdown, sorted({w.code for w in doc.warnings})


def _pypdf(path: Path):
    from pypdf import PdfReader

    return "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages), None


_markitdown = None


def _markitdown_convert(path: Path):
    global _markitdown
    if _markitdown is None:
        from markitdown import MarkItDown

        _markitdown = MarkItDown(enable_plugins=False)
    return _markitdown.convert(str(path)).text_content, None


TOOLS = {
    "pypdf": (_pypdf, {".pdf"}),
    "markitdown": (_markitdown_convert, {".pdf", ".docx"}),
    "contextmd": (lambda p: _contextmd(p, False), {".pdf", ".docx", ".doc"}),
    "contextmd-cleaned": (lambda p: _contextmd(p, True), {".pdf", ".docx", ".doc"}),
}


# ── Scoring ─────────────────────────────────────────────────────────────────

_ESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")  # Markdown backslash escapes, e.g. "A\|B" -> "A|B"


_LINK = re.compile(r"(?<!!)\[([^\]]*)\]\([^)\s]*\)")  # [visible text](url) -> visible text


def _plain(text: str) -> str:
    return _ESCAPE.sub(r"\1", _LINK.sub(r"\1", text))


def _flat(text: str) -> str:
    return " ".join(_plain(text).split())


def _count(fact: str, flat: str) -> int:
    pattern = r"(?<![\w.])" + re.escape(" ".join(fact.split())) + r"(?!\w)"
    return len(re.findall(pattern, flat))


def _row_ok(row, lines) -> bool:
    cells = [c for c in row if c]
    for line in lines:
        pos = 0
        for c in cells:
            found = line.find(c, pos)
            if found < 0:
                break
            pos = found + len(c)
        else:
            return True
    return False


def expected_count(fact: str, facts: list[str]) -> int:
    """How often a fact occurs in the source: "12" is both a table value and part of a Thai sentence."""
    return sum(_count(fact, " ".join(f.split())) for f in facts)


def score(case: dict, output: str, warnings) -> dict:
    flat = _flat(output)
    facts = case.get("facts", [])
    counts = {f: _count(f, flat) for f in facts}
    expected = {f: expected_count(f, facts) for f in facts}
    lines = [" ".join(_plain(l).split()) for l in output.splitlines()]
    result = {
        "facts_expected": len(counts),
        "facts_found": sum(1 for f, n in counts.items() if n >= expected[f]),
        "missing": sorted(f for f, n in counts.items() if n < expected[f]),
        "duplicated": sorted(f for f, n in counts.items() if n > expected[f]),
        "rows_expected": len([r for r in case.get("rows", [])[1:]]),
        "rows_ok": sum(_row_ok(r, lines) for r in case.get("rows", [])[1:]),  # data rows; header row checked as facts
        "invented": sorted(a for a in case.get("absent", []) if a.lower() in flat.lower()),
        "headers_left": {h: _count(h, flat) for h in case.get("headers", [])},
        "repeats_kept": {s: _count(s, flat) for s in case.get("repeats", {})},
        "tokens": tokens.count(output),
        "characters": len(output),
    }
    if "order" in case:
        positions = [flat.find(" ".join(s.split())) for s in case["order"]]
        result["in_order"] = min(positions) >= 0 and positions == sorted(positions)
    if warnings is not None:
        expected = case.get("warnings", set())
        result["warnings_detected"] = sorted(expected & set(warnings))
        result["warnings_missed"] = sorted(expected - set(warnings))
        result["false_alarms"] = sorted(set(warnings) - expected)
    return result


def run_one(tool: str, path: Path, case: dict) -> dict:
    fn, formats = TOOLS[tool]
    if path.suffix not in formats:
        return {"status": "not_applicable"}
    times, output, warnings = [], None, None
    try:
        for _ in range(RUNS):
            started = time.perf_counter()
            output, warnings = fn(path)
            times.append(time.perf_counter() - started)
    except ConversionError as e:
        return {"status": "failed", "error": e.code, "expected_failure": bool(case.get("expect_failure"))}
    except Exception as e:  # noqa: BLE001 - a comparison tool failing is a result, not a crash
        return {"status": "failed", "error": type(e).__name__, "expected_failure": bool(case.get("expect_failure"))}
    result = {"status": "ok", "median_ms": round(statistics.median(times) * 1000, 1), **score(case, output, warnings)}
    if case.get("expect_failure"):
        result["note"] = "converted a file that was expected to be refused"
    return result


def environment() -> dict:
    return {
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "versions": {p: version(p) for p in ["pdfplumber", "pdfminer.six", "python-docx", "pypdf", "markitdown",
                                             "mammoth", "tiktoken"]},
        "tokenizer": tokens.ENCODING if tokens.available() else "unavailable",
        "runs_per_measurement": RUNS,
        "timing": "wall clock, median of runs, in-process (no HTTP or worker process), warm after the first run",
        "network_guard": os.environ.get("CONTEXTMD_BLOCK_NETWORK") == "1",
    }


def _cell(r: dict, case: dict) -> list[str]:
    if r["status"] == "not_applicable":
        return ["n/a"] + [""] * 7
    if r["status"] == "failed":
        label = f"refused ({r['error']})" if r["expected_failure"] else f"FAILED ({r['error']})"
        return [label] + [""] * 7
    facts = f"{r['facts_found']}/{r['facts_expected']}" if r["facts_expected"] else "–"
    rows = f"{r['rows_ok']}/{r['rows_expected']}" if r["rows_expected"] else "–"
    order = {True: "yes", False: "NO"}.get(r.get("in_order"), "–")
    warn = (f"{len(r['warnings_detected'])}/{len(r['warnings_detected']) + len(r['warnings_missed'])}"
            + (f", {len(r['false_alarms'])} false" if r["false_alarms"] else "")) if "warnings_detected" in r else "none"
    left = sum(r["headers_left"].values())
    return ["ok", facts, str(len(r["duplicated"])), rows, order, warn,
            str(left) if r["headers_left"] else "–", f"{r['tokens']} / {r['median_ms']} ms"]


def markdown_report(results: dict, env: dict, cases: dict) -> str:
    out = ["# Benchmark results", "", f"Generated {env['date']} on {env['platform']} ({env['machine']}, "
           f"{env['cpu_count']} CPUs), Python {env['python']}. Tokenizer: {env['tokenizer']}. "
           f"Network guard on: {env['network_guard']}.", "",
           "Versions: " + ", ".join(f"{k} {v}" for k, v in env["versions"].items()) + ".", "",
           "Columns: facts found / expected; values found more than once; table rows with label and values on one "
           "line; sentence order; warnings detected / expected (and false alarms); repeated headers left; "
           "tokens / median time.", ""]
    head = "| Fixture | Tool | Result | Facts | Dup. | Rows | Order | Warnings | Headers left | Tokens / time |"
    out += [head, "|" + " --- |" * 10]
    for name, per_tool in results.items():
        for tool, r in per_tool.items():
            out.append(f"| {name} | {tool} | " + " | ".join(_cell(r, cases[name])) + " |")
    out += ["", "## Missing or duplicated facts", ""]
    for name, per_tool in results.items():
        for tool, r in per_tool.items():
            if r.get("missing") or r.get("duplicated") or r.get("invented"):
                out.append(f"- {name}, {tool}: missing {r['missing'] or 'none'}; duplicated {r['duplicated'] or 'none'}"
                           + (f"; invented {r['invented']}" if r.get("invented") else ""))
    return "\n".join(out) + "\n"


def main() -> None:
    g.main()  # same fixtures as the tests
    cases = _cases()
    results = {}
    for name, case in cases.items():
        results[name] = {tool: run_one(tool, FIX / name, case) for tool in TOOLS}
        print(f"{name:28} " + "  ".join(f"{t}:{r['status']}" for t, r in results[name].items()))
    env = environment()
    OUT.mkdir(parents=True, exist_ok=True)
    payload = {"environment": env, "fixtures": {n: c["kind"] for n, c in cases.items()}, "results": results}
    (OUT / "latest.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=sorted) + "\n",
                                     encoding="utf-8")
    (OUT / "latest.md").write_text(markdown_report(results, env, cases), encoding="utf-8")
    print(f"wrote {OUT / 'latest.json'} and latest.md")


if __name__ == "__main__":
    main()
