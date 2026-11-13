"""Exercise the adapter with native carriers/runtime/rendering, without model downloads."""

import json

import pytest

pytest.importorskip(
    "chowder", reason="install the chowder extra to test its native adapter"
)

import pdf_parser_chowder as adapter
from chowder.pdf.types import ContentBlock, DocumentEnvelope, PageResult
from chowder.pipeline import ErrorEnvelope, Pipeline, Stage, WorkUnit


def page(text="body", **kwargs):
    return PageResult(
        content=[
            ContentBlock(
                kind="text", text=text, bbox=(0, 0, 10, 10), bbox_px=(0, 0, 10, 10)
            )
        ],
        route="FAST",
        **kwargs,
    )


def envelope(unit, text="body", **kwargs):
    return WorkUnit(
        payload=DocumentEnvelope(
            doc_id=unit.unit_id, page_count=1, pages=[page(text)], **kwargs
        ),
        parent_id=unit.unit_id,
    )


class Emit(Stage):
    def __init__(self, emit):
        self.emit = emit

    def run(self, stream):
        for unit in stream:
            yield from self.emit(unit)


def run(tmp_path, monkeypatch, emit, names=("one",)):
    inputs = []
    for name in names:
        path = tmp_path / f"{name}.pdf"
        path.write_bytes(b"synthetic input; model stages replaced")
        inputs.append(path)
    monkeypatch.setattr(
        adapter, "_build_pipeline", lambda: Pipeline.linear([Emit(emit)])
    )
    output = tmp_path / "prediction" / "markdown"
    return inputs, output


def test_native_normal_multiple_documents(tmp_path, monkeypatch):
    inputs, output = run(
        tmp_path, monkeypatch, lambda u: [envelope(u, u.parent_id)], ("one", "two")
    )
    adapter.to_markdown(inputs, None, output)
    assert [(output / f"{p.stem}.md").read_text() for p in inputs] == ["one", "two"]
    assert not (output.parent / "failures.json").exists()


def test_out_of_order_shards_are_complete_and_rendered_together(tmp_path, monkeypatch):
    def emit(unit):
        for index in [2, 0, 1]:
            yield WorkUnit(
                payload=DocumentEnvelope(
                    doc_id=f"{unit.unit_id}#s{index}",
                    page_count=1,
                    pages=[page(str(index))],
                    source_unit_id=unit.unit_id,
                    shard_index=index,
                    page_offset=index,
                    pages_total=3,
                ),
                parent_id=unit.unit_id,
            )

    inputs, output = run(tmp_path, monkeypatch, emit)
    adapter.to_markdown(inputs, None, output)
    expected = adapter.render_document_markdown(
        DocumentEnvelope(
            doc_id="one", page_count=3, pages=[page(str(i)) for i in range(3)]
        ),
        table_format="html",
    )
    assert (output / "one.md").read_text() == expected
    assert all(str(i) in expected for i in range(3))


def test_successfully_empty_page_is_valid(tmp_path, monkeypatch):
    def emit(unit):
        yield WorkUnit(
            payload=DocumentEnvelope(
                doc_id=unit.unit_id, page_count=1, pages=[PageResult(route="EMPTY")]
            ),
            parent_id=unit.unit_id,
        )

    inputs, output = run(tmp_path, monkeypatch, emit)
    adapter.to_markdown(inputs, None, output)
    assert (output / "one.md").read_text() == ""


def invalid_emission(case, unit):
    if case == "error":
        return [
            ErrorEnvelope(
                item=unit,
                exception=ValueError("injected document error"),
                stage_name="audit",
            )
        ]
    if case == "missing":
        return []
    env = DocumentEnvelope(doc_id=unit.unit_id, page_count=1, pages=[page()])
    if case == "incomplete":
        env = env.replace(incomplete=True)
    elif case == "wrong-count":
        env = env.replace(page_count=2)
    elif case == "failed-page":
        env = env.replace(pages=[page(error="failed page")])
    elif case == "unknown-source":
        env = env.replace(doc_id="unknown")
    elif case == "out-of-bounds":
        env = env.replace(page_offset=2, pages_total=1)
    elif case == "missing-shard":
        env = env.replace(pages_total=2)
    item = WorkUnit(payload=env, parent_id=unit.unit_id)
    if case == "duplicate-page":
        return [item, item]
    if case == "inconsistent-totals":
        return [
            item,
            WorkUnit(
                payload=env.replace(pages_total=2, page_offset=1),
                parent_id=unit.unit_id,
            ),
        ]
    if case == "unexpected":
        return [unit]
    return [item]


@pytest.mark.parametrize(
    "case",
    [
        "error",
        "missing",
        "incomplete",
        "wrong-count",
        "failed-page",
        "unknown-source",
        "out-of-bounds",
        "missing-shard",
        "duplicate-page",
        "inconsistent-totals",
        "unexpected",
    ],
)
def test_invalid_results_fail_and_remove_stale_markdown(tmp_path, monkeypatch, case):
    inputs, output = run(
        tmp_path, monkeypatch, lambda unit: invalid_emission(case, unit)
    )
    output.mkdir(parents=True)
    (output / "one.md").write_text("stale output")
    with pytest.raises(adapter.BenchmarkParseError, match="benchmark failed"):
        adapter.to_markdown(inputs, None, output)
    assert not (output / "one.md").exists()
    failures = json.loads((output.parent / "failures.json").read_text())["failures"]
    assert failures and all("error" in failure for failure in failures)


def test_duplicate_filename_stems_rejected(tmp_path, monkeypatch):
    inputs, output = run(tmp_path, monkeypatch, lambda u: [envelope(u)])
    with pytest.raises(ValueError, match="unique filename stems"):
        adapter.to_markdown(inputs * 2, None, output)


def test_one_failed_document_prevents_partial_publication(tmp_path, monkeypatch):
    def emit(unit):
        if unit.parent_id == "one":
            yield envelope(unit)

    inputs, output = run(tmp_path, monkeypatch, emit, ("one", "two"))
    with pytest.raises(adapter.BenchmarkParseError):
        adapter.to_markdown(inputs, None, output)
    assert not list(output.glob("*.md"))


def test_pipeline_exception_reports_failure_without_stale_output(tmp_path, monkeypatch):
    def emit(unit):
        raise RuntimeError("injected runtime failure")
        yield

    inputs, output = run(tmp_path, monkeypatch, emit)
    with pytest.raises(adapter.BenchmarkParseError):
        adapter.to_markdown(inputs, None, output)
    assert not list(output.glob("*.md"))
    assert (output.parent / "failures.json").is_file()


def test_successful_retry_removes_old_failure_diagnostics(tmp_path, monkeypatch):
    inputs, output = run(
        tmp_path, monkeypatch, lambda unit: invalid_emission("missing", unit)
    )
    with pytest.raises(adapter.BenchmarkParseError):
        adapter.to_markdown(inputs, None, output)
    monkeypatch.setattr(
        adapter,
        "_build_pipeline",
        lambda: Pipeline.linear([Emit(lambda u: [envelope(u)])]),
    )
    adapter.to_markdown(inputs, None, output)
    assert (output / "one.md").read_text() == "body"
    assert not (output.parent / "failures.json").exists()
