"""Run Chowder's production PDF DAG and export complete documents for evaluation.

The benchmark intentionally uses internal engine APIs and bypasses the durable SQL
result cache. Keep this adapter tested against the Chowder checkout under evaluation.
All documents share one native pipeline run; shard results are assembled in page
order before the shared Markdown renderer exports HTML tables for TEDS.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from chowder._native import run_pipeline
from chowder.pdf.markdown_export import render_document_markdown
from chowder.pdf.pipeline import build_pdf_pipeline
from chowder.pdf.types import DocumentEnvelope, PageResult
from chowder.pipeline import ErrorEnvelope, Pipeline, WorkUnit


class BenchmarkParseError(RuntimeError):
    """A benchmark run did not produce complete output for every input."""


@dataclass
class _Document:
    name: str
    pages: dict[int, PageResult] = field(default_factory=dict)
    total: int | None = None
    envelopes: int = 0

    def add(self, envelope: DocumentEnvelope) -> None:
        count = envelope.page_count
        offset = envelope.page_offset
        total = envelope.pages_total if envelope.pages_total is not None else count
        if envelope.incomplete:
            raise ValueError("incomplete document envelope")
        if count != len(envelope.pages) or count < 0:
            raise ValueError("envelope page count does not match its pages")
        if offset < 0 or total < 0 or offset + count > total:
            raise ValueError("page range lies outside document bounds")
        if self.total is not None and total != self.total:
            raise ValueError("inconsistent document page totals")
        if count == 0 and self.envelopes:
            raise ValueError("duplicate empty document envelope")
        for index, page in enumerate(envelope.pages, start=offset):
            if index in self.pages:
                raise ValueError(f"duplicate page at offset {index}")
            if page.error is not None or page.route == "FAILED":
                raise ValueError(f"failed page at offset {index}")
        self.total = total
        self.envelopes += 1
        self.pages.update(enumerate(envelope.pages, start=offset))

    def complete(self) -> DocumentEnvelope:
        if self.total is None or not self.envelopes:
            raise ValueError("no document envelope produced")
        if len(self.pages) != self.total:
            raise ValueError(
                f"missing pages: expected {self.total}, got {len(self.pages)}"
            )
        # Bounds and uniqueness were checked on admission, so this also proves coverage.
        return DocumentEnvelope(
            doc_id=self.name,
            page_count=self.total,
            pages=[self.pages[index] for index in range(self.total)],
        )


def _build_pipeline() -> Pipeline:
    return build_pdf_pipeline()


def to_markdown(doc_paths, _, output_dir):
    """Export complete results, or write failures.json and raise without partial output.

    Selected stale Markdown files are removed before starting. A successful empty
    document remains valid; a missing/failed/incomplete document is a run failure.
    """
    paths = [Path(path) for path in doc_paths]
    names = [path.stem for path in paths]
    if len(set(names)) != len(names):
        raise ValueError("benchmark inputs must have unique filename stems")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    diagnostics = output.parent / "failures.json"
    diagnostics.unlink(missing_ok=True)
    for name in names:
        (output / f"{name}.md").unlink(missing_ok=True)

    documents = {name: _Document(name) for name in names}
    identities: dict[str, str] = {}
    failures: list[dict[str, str]] = []

    def units():
        for path in paths:
            unit = WorkUnit(payload=path.read_bytes(), parent_id=path.stem)
            identities[unit.unit_id] = path.stem
            yield unit

    stream = None
    try:
        stream = run_pipeline(_build_pipeline(), units())
        for item in stream:
            if isinstance(item, ErrorEnvelope):
                failures.append(
                    {"stage": item.stage_name, "error": str(item.exception)}
                )
                continue
            if not isinstance(item, WorkUnit) or not isinstance(
                item.payload, DocumentEnvelope
            ):
                failures.append(
                    {"error": f"unexpected pipeline output: {type(item).__name__}"}
                )
                continue
            envelope = item.payload
            name = identities.get(envelope.source_unit_id or envelope.doc_id)
            if name is None:
                failures.append({"error": "output has no matching input identity"})
                continue
            try:
                documents[name].add(envelope)
            except ValueError as exc:
                failures.append({"document": name, "error": str(exc)})
    except (OSError, ValueError, RuntimeError) as exc:
        failures.append({"stage": "pipeline", "error": str(exc)})
    finally:
        close = getattr(stream, "close", None)
        if close is not None:
            close()

    rendered: dict[str, str] = {}
    for name, document in documents.items():
        try:
            envelope = document.complete()
            rendered[name] = render_document_markdown(envelope, table_format="html")
        except (ValueError, TypeError, RuntimeError) as exc:
            failures.append({"document": name, "error": str(exc)})
    if failures:
        diagnostics.write_text(
            json.dumps({"failures": failures}, indent=2) + "\n", encoding="utf-8"
        )
        raise BenchmarkParseError(
            f"Chowder benchmark failed with {len(failures)} error(s); see {diagnostics}"
        )
    for name, markdown in rendered.items():
        (output / f"{name}.md").write_text(markdown, encoding="utf-8")
