"""Generate selected-run notices from its recorded installed environment.

Run with the interpreter that produced prediction/chowder/provenance.json. The
inherited upstream license collection is retained byte-for-byte on every refresh.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from importlib import metadata
from pathlib import Path

LEGACY_START = b"=== INHERITED UPSTREAM LICENSE COLLECTION ===\n"
LEGACY_END = b"\n=== END INHERITED UPSTREAM LICENSE COLLECTION ===\n"


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def license_label(info) -> str:
    expression = info.get("License-Expression")
    if expression:
        return expression
    declared = info.get("License", "").strip()
    if declared and "\n" not in declared and len(declared) < 160:
        return declared
    classifiers = [
        item.split(" :: ")[-1]
        for item in info.get_all("Classifier", [])
        if item.startswith("License :: ") and item != "License :: OSI Approved"
    ]
    return " / ".join(classifiers) or "See collected license text"


def license_files(dist):
    for file in sorted(dist.files or [], key=str):
        path = Path(str(file))
        named_license = re.match(
            r"^(LICEN[CS]ES?|NOTICE|COPYING|COPYRIGHT|THIRD[_-]?PARTY[_-]?NOTICES?)(?:[._-]|$)",
            path.name,
            re.IGNORECASE,
        )
        in_license_directory = any(
            part.lower() in {"license", "licenses", "licence", "licences"}
            for part in path.parts[:-1]
        )
        if named_license or in_license_directory:
            yield file


def generate(root: Path) -> dict:
    provenance = json.loads((root / "prediction/chowder/provenance.json").read_text())
    run_id = provenance["run_id"]
    expected = {
        canonical(name): version
        for name, version in provenance["installed_packages"].items()
    }
    distributions = {canonical(d.metadata["Name"]): d for d in metadata.distributions()}
    actual = {name: d.version for name, d in distributions.items()}
    if actual != expected:
        raise ValueError(
            "Interpreter packages do not match the selected run provenance"
        )
    bundle_path = root / "THIRD_PARTY_LICENSES.txt"
    existing = bundle_path.read_bytes()
    if LEGACY_START in existing:
        legacy = existing.split(LEGACY_START, 1)[1].split(LEGACY_END, 1)[0]
    else:
        legacy = existing
    rows = []
    blocks = []
    file_count = 0
    for name in sorted(distributions):
        dist = distributions[name]
        label = license_label(dist.metadata)
        files = list(license_files(dist))
        rows.append(
            "| "
            + " | ".join(
                value.replace("|", "\\|").replace("\n", " ")
                for value in [
                    dist.metadata["Name"],
                    dist.version,
                    label,
                    str(len(files)),
                ]
            )
            + " |"
        )
        blocks.append(
            f"\n--- {dist.metadata['Name']} {dist.version} ---\nDeclared license: {label}\n"
        )
        if not files:
            blocks.append(
                "No separate license file is recorded in this installed distribution.\n"
            )
        for file in files:
            # Record package-relative paths, never the interpreter's absolute location.
            raw = Path(dist.locate_file(file)).read_bytes()
            try:
                text = raw.decode("utf-8")
                encoding = "utf-8"
            except UnicodeDecodeError:
                # PDFium's bundled FreeType notice uses Latin-1 for its copyright symbol.
                text = raw.decode("latin-1")
                encoding = "latin-1"
            digest = hashlib.sha256(raw).hexdigest()
            blocks.append(
                f"\nFile: {file}\nSource encoding: {encoding}; original SHA-256: {digest}\n{text}\n"
            )
            file_count += 1
    notices = (
        """# Third-party notices

The benchmark source is licensed under **Apache-2.0**; see [LICENSE](LICENSE).
Chowder's own package metadata also declares Apache-2.0.

## Dataset

| Name | Source | Declared license |
| --- | --- | --- |
| DP-Bench | https://huggingface.co/datasets/upstage/dp-bench | MIT |

The dataset attribution is retained from upstream.

## Selected Chowder run environment

This table records the exact installed distribution versions from the selected
`{run_id}` run, checked against
[prediction/chowder/provenance.json](prediction/chowder/provenance.json).
It is an environment snapshot, not the dependency list for every optional engine
or a claim that every installed distribution was exercised by every PDF.
The lockfile defines the separate development/installation dependency graph.
License labels below are reported package metadata; full collected texts and
bundled dependency notices are in [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
The benchmark itself was imported from source rather than installed as a distribution.

| Distribution | Version | Declared license | Collected license/notice files |
| --- | --- | --- | ---: |
""".format(run_id=run_id)
        + "\n".join(rows)
        + """

## Inherited upstream license collection

The original upstream license collection is preserved in the explicitly marked
historical section of `THIRD_PARTY_LICENSES.txt`, including notices for engines
and dependencies outside the selected run environment. Those historical package
versions and generated metadata do not describe the maintained snapshot above;
the root LICENSE governs this benchmark's current source.

To refresh the selected-run snapshot, use the same interpreter recorded in its
provenance (all installed distribution names/versions must match):

```sh
./scripts/generate-licenses.sh /path/to/measured-environment/bin/python
```
"""
    )
    current = (
        f"Selected Chowder run: {run_id}\n"
        "Declared licenses and package-relative license/notice files.\n"
        "The benchmark's current root license is Apache-2.0.\n"
        "Historical upstream texts are retained separately below.\n"
        "=== SELECTED RUN LICENSE COLLECTION ===\n" + "".join(blocks)
    ).encode()
    bundle = current + b"\n" + LEGACY_START + legacy + LEGACY_END
    # Validate/read everything before replacing either output.
    (root / "THIRD_PARTY_NOTICES.md").write_text(notices, encoding="utf-8")
    bundle_path.write_bytes(bundle)
    return {
        "distributions": len(rows),
        "collected_files": file_count,
        "inherited_collection_sha256": hashlib.sha256(legacy).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    print(json.dumps(generate(args.root), indent=2))


if __name__ == "__main__":
    main()
