import importlib.util
import json
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    "generate_licenses", Path(__file__).parents[1] / "scripts/generate_licenses.py"
)
licenses = importlib.util.module_from_spec(spec)
spec.loader.exec_module(licenses)


def fixture(tmp_path, monkeypatch, version="1.0"):
    (tmp_path / "prediction/chowder").mkdir(parents=True)
    (tmp_path / "prediction/chowder/provenance.json").write_text(
        json.dumps(
            {"run_id": "test-cpu", "installed_packages": {"sample-package": "1.0"}}
        )
    )
    (tmp_path / "THIRD_PARTY_LICENSES.txt").write_bytes(b"Original copyright\r\n")
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text("old notices")
    (tmp_path / "LICENSE.txt").write_text("Sample copyright and license")
    info = Message()
    info["Name"] = "sample_package"
    info["License-Expression"] = "Apache-2.0"
    dist = SimpleNamespace(
        metadata=info,
        version=version,
        files=[Path("LICENSE.txt"), Path("data/license-manager/payload.json.gz")],
        locate_file=lambda p: tmp_path / p,
    )
    monkeypatch.setattr(licenses.metadata, "distributions", lambda: [dist])


def test_refresh_preserves_original_text_and_is_idempotent(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    result = licenses.generate(tmp_path)
    before = (tmp_path / "THIRD_PARTY_LICENSES.txt").read_bytes()
    notices = (tmp_path / "THIRD_PARTY_NOTICES.md").read_text()
    assert result["collected_files"] == 1
    assert b"Original copyright\r\n" in before
    assert b"Sample copyright and license" in before
    assert b"payload.json.gz" not in before
    assert str(tmp_path) not in before.decode()
    assert "sample_package | 1.0 | Apache-2.0 | 1" in notices
    assert licenses.generate(tmp_path) == result
    assert (tmp_path / "THIRD_PARTY_LICENSES.txt").read_bytes() == before


def test_mismatched_environment_does_not_overwrite_notices(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch, version="2.0")
    with pytest.raises(ValueError, match="do not match"):
        licenses.generate(tmp_path)
    assert (
        tmp_path / "THIRD_PARTY_LICENSES.txt"
    ).read_bytes() == b"Original copyright\r\n"
    assert (tmp_path / "THIRD_PARTY_NOTICES.md").read_text() == "old notices"


def test_collects_named_third_party_notices_and_nested_license_texts(
    tmp_path, monkeypatch
):
    fixture(tmp_path, monkeypatch)
    (tmp_path / "licenses").mkdir()
    (tmp_path / "licenses/Apache-2.0.txt").write_text("Nested Apache text")
    (tmp_path / "ThirdPartyNotices.txt").write_text("Bundled dependency notices")
    dist = next(iter(licenses.metadata.distributions()))
    dist.files.extend([Path("licenses/Apache-2.0.txt"), Path("ThirdPartyNotices.txt")])
    result = licenses.generate(tmp_path)
    assert result["collected_files"] == 3
    bundle = (tmp_path / "THIRD_PARTY_LICENSES.txt").read_text()
    assert "Nested Apache text" in bundle
    assert "Bundled dependency notices" in bundle


def test_latin1_copyright_notice_is_retained_as_unicode(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    (tmp_path / "LICENSE.txt").write_bytes(b"Copyright \xa9 FreeType")
    licenses.generate(tmp_path)
    bundle = (tmp_path / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8")
    assert "Copyright © FreeType" in bundle
    assert "Source encoding: latin-1" in bundle
