"""Unit tests for the OpenAPI SHA-256 watch script."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import check_openapi  # noqa: E402


def test_compute_sha256_normalizes_crlf() -> None:
    lf = b"info:\n  version: 1.1.0-beta\n"
    crlf = b"info:\r\n  version: 1.1.0-beta\r\n"
    assert check_openapi.compute_sha256(lf) == check_openapi.compute_sha256(crlf)


def test_extract_spec_version() -> None:
    sample = (
        b"components:\n  schemas: {}\n"
        b"info:\n  title: Osmund API\n  version: 1.2.0-beta\n"
        b"openapi: 3.1.0\n"
    )
    assert check_openapi.extract_spec_version(sample) == "1.2.0-beta"
    assert check_openapi.extract_spec_version(b"openapi: 3.1.0\n") == "unknown"


def test_baseline_roundtrip(tmp_path: Path) -> None:
    baseline = tmp_path / "openapi.sha256"
    assert check_openapi.read_baseline_sha(baseline) is None

    digest = check_openapi.compute_sha256(b"openapi: 3.1.0\n")
    check_openapi.write_baseline_sha(baseline, digest)
    assert check_openapi.read_baseline_sha(baseline) == digest
    assert baseline.read_text(encoding="utf-8") == f"{digest}  openapi.yaml\n"
