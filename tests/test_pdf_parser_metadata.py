import json

import pytest

import pdf_parser


@pytest.mark.parametrize(
    "info,processor,machine,expected",
    [
        ({"brand_raw": "Reported CPU"}, "arm", "arm64", "Reported CPU"),
        ({}, "arm", "arm64", "arm"),
        ({}, "", "arm64", "arm64"),
        ({}, "", "", "unknown"),
    ],
)
def test_summary_cpu_metadata_has_portable_fallback(
    tmp_path, monkeypatch, info, processor, machine, expected
):
    inputs = tmp_path / "pdfs"
    inputs.mkdir()
    (inputs / "one.pdf").write_bytes(b"fixture")
    monkeypatch.setattr(pdf_parser, "__file__", str(tmp_path / "src" / "pdf_parser.py"))
    monkeypatch.setattr(pdf_parser, "version", lambda name: {"chowder": "0.1.0"}[name])
    monkeypatch.setattr(pdf_parser.cpuinfo, "get_cpu_info", lambda: info)
    monkeypatch.setattr(pdf_parser.platform, "processor", lambda: processor)
    monkeypatch.setattr(pdf_parser.platform, "machine", lambda: machine)
    calls = []
    monkeypatch.setattr(
        pdf_parser,
        "ENGINE_DISPATCH",
        {"chowder": lambda *args: calls.append(args)},
    )
    pdf_parser.process_markdown("chowder", str(inputs))
    summary = json.loads((tmp_path / "prediction/chowder/summary.json").read_text())
    assert len(calls) == 1
    assert summary["engine_version"] == "0.1.0"
    assert summary["processor"] == expected
    assert summary["document_count"] == 1
