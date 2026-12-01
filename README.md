# OpenDataLoader Benchmark — Chowder variant

This is the Chowder-maintained variant of the [OpenDataLoader Benchmark](https://github.com/opendataloader-project/opendataloader-bench), based on upstream commit [`7af1d8f`](https://github.com/opendataloader-project/opendataloader-bench/tree/7af1d8f4d0c09f51ea1a5c6ba5f66e993286d109). It adds a Chowder PDF adapter and a verified CPU benchmark run using OpenDataLoader’s corpus and evaluator.

[Benchmark results](#benchmark-results) · [Measurement context](#measurement-context) · [Running Chowder](#running-chowder)

## Benchmark results

| Engine | Overall | Reading Order | Table | Heading | Recorded time (s/page) | License |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **chowder** | **0.937** | **0.958** | **0.942** | **0.880** | 0.739 | Apache-2.0 |
| opendataloader-hybrid | 0.907 | 0.934 | 0.928 | 0.821 | 0.463 | Apache-2.0 |
| nutrient | 0.885 | 0.925 | 0.708 | 0.819 | 0.008 | Commercial |
| docling | 0.882 | 0.898 | 0.887 | 0.824 | 0.762 | MIT |
| marker | 0.861 | 0.890 | 0.808 | 0.796 | 53.932 | GPL-3.0 |
| unstructured-hires | 0.841 | 0.904 | 0.588 | 0.749 | 3.008 | Apache-2.0 |
| edgeparse | 0.837 | 0.894 | 0.717 | 0.706 | 0.036 | Apache-2.0 |
| opendataloader | 0.831 | 0.902 | 0.489 | 0.739 | 0.015 | Apache-2.0 |
| mineru | 0.831 | 0.857 | 0.873 | 0.743 | 5.962 | AGPL-3.0 |
| pymupdf4llm | 0.732 | 0.885 | 0.401 | 0.412 | 0.091 | AGPL-3.0 |
| unstructured | 0.686 | 0.882 | 0.000 | 0.388 | 0.077 | Apache-2.0 |
| markitdown | 0.589 | 0.844 | 0.273 | 0.000 | 0.114 | MIT |
| liteparse | 0.576 | 0.866 | 0.000 | 0.000 | 1.061 | Apache-2.0 |

Scores range from 0 to 1, with higher values indicating better quality. Reading Order measures
text sequence, Table uses TEDS to measure table structure and cell text, and Heading measures
heading hierarchy.
Bold marks the highest recorded quality score in each column. Recorded times come from
different hardware and settings, so they do not support a controlled speed comparison.
See the [upstream metric definitions](https://github.com/opendataloader-project/opendataloader-bench/blob/7af1d8f4d0c09f51ea1a5c6ba5f66e993286d109/README.md#3-metrics).

### Measurement context

**Chowder 0.1.0** ran on 2026-11-30 on an Apple M2 Pro CPU (`CHOWDER_ACCEL=cpu`)
with Python 3.13.5, pypdfium2 5.13.0 and ONNX Runtime 1.31.1.
The [verified macOS release wheel](https://github.com/chowderai/chowder/actions/runs/46202658429) was built from
engine revision `0372537e92ff20e97e20bb27277d53986e25cf31`. Benchmark revision `d72d0735cbca1cba151cde6c35ae0de6e442f1f9`
produced the selected outputs.

All 200 one-page PDFs produced complete Markdown and evaluation records. Scores were
**0.937262** overall, **0.957620** for reading order,
**0.941990** for tables (TEDS), and **0.880486** for headings.
Eligible counts were 200 for reading order, 42 for tables, and 107 for headings.
All four Chowder CI quality floors passed.

Parsing took **147.761 seconds**, or **0.739 seconds/page**.
The run included model and session initialization, used cached verified model files, and bypassed
SQL's durable parse-result cache. The [Chowder 0.0.1 measurement](https://github.com/chowderai/opendataloader-bench/tree/129f9c0af791398dfcc9b314a4d16cb6dbaafcbe#measurement-context)
used the same PDF corpus.

**Other engines:** the table and charts use the recorded results and timings from the pinned
upstream revision. The engines were measured in separate runs with different hardware, versions,
and CPU or GPU settings. Their original metadata is in the `evaluation.json` and `summary.json`
files under [`prediction/`](prediction/).

[Chowder provenance](prediction/chowder/provenance.json) records the wheel hash, corpus hashes,
model identities, runtime configuration and installed dependency versions.
[Output hashes](prediction/chowder/output-manifest.json) identify the exact verified 200 Markdown
files and evaluation/summary payloads. The manifest covers those 203 measurement payloads;
provenance and the manifest itself are supplemental records.

## Running Chowder

Install Python 3.13 or later, Git LFS, and [uv](https://docs.astral.sh/uv/getting-started/installation/).
The benchmark resolves Chowder from a sibling checkout named `chowder`, including when resolving
base dependencies.

Clone both repositories and fetch the benchmark PDFs before the first sync.

```sh
mkdir chowder-benchmark
cd chowder-benchmark
git clone https://github.com/chowderai/chowder.git chowder
git clone https://github.com/chowderai/opendataloader-bench.git opendataloader-bench
cd opendataloader-bench
git lfs install
git lfs pull
```

From the sibling `chowder` checkout, follow Chowder’s
[source development guide](https://github.com/chowderai/chowder/blob/main/CONTRIBUTING.md#source-development)
to install the native build prerequisites, build the pinned native reader libraries, and load
the generated `build.env`. This exports `FFMPEG_DIR`. Keep the generated native libraries in
place while using the editable checkout.

Return to `opendataloader-bench` in the same shell so the environment is available to
`uv sync`. Install the Chowder adapter dependencies, test the adapter, and rerun the
benchmark on CPU.

```sh
uv sync --extra chowder --extra dev
uv run --extra chowder python -m pytest tests/test_pdf_parser_chowder.py
CHOWDER_ACCEL=cpu uv run --extra chowder src/run.py --engine chowder --force
```

For the published run's exact engine and benchmark revisions, see [Measurement context](#measurement-context)
and [Chowder provenance](prediction/chowder/provenance.json). The adapter uses Chowder's production
PDF pipeline and renders HTML tables so the evaluator can score row and column spans. It uses
internal Chowder APIs and bypasses SQL's durable parse-result cache.

Every input must produce complete output with unique, contiguous page coverage. Missing,
incomplete, failed, duplicated, or unidentifiable results fail the run; an empty successfully
parsed page is valid. Failure diagnostics are written to `prediction/chowder/failures.json`,
and the runner exits nonzero before evaluation or chart generation. Selected stale Markdown
outputs are removed before parsing so a failed run cannot reuse them.

For general runner options and setup for other engines, see the
[upstream reproduction guide](https://github.com/opendataloader-project/opendataloader-bench/blob/7af1d8f4d0c09f51ea1a5c6ba5f66e993286d109/README.md#4-reproduce-the-benchmark).

## Charts and raw results

![Benchmark comparison](charts/benchmark.png)

![Quality breakdown](charts/benchmark_quality.png)

The [Chowder evaluation](prediction/chowder/evaluation.json) includes the exact scores and document-level
results. Each engine's evaluation and run summary are available under [`prediction/`](prediction/).

## Third-party notices

[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) describes the exact selected Chowder run
environment. It distinguishes that snapshot from the lockfile's optional-engine dependency graph.
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) collects its installed license/notice files
and retains the inherited upstream collection in a labeled historical section.

To regenerate it, use the interpreter from the selected run recorded in
`prediction/chowder/provenance.json`:

```sh
./scripts/generate-licenses.sh /path/to/measured-environment/bin/python
```

The generator checks installed distribution names and versions before writing either notice file.
It does not install packages, resolve dependencies or download models.
