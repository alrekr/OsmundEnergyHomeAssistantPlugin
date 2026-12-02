#!/usr/bin/env python3
"""Check the live Osmund Energi OpenAPI YAML against the stored SHA-256 baseline.

Usage:
    python3 scripts/check_openapi.py            # exit 0 if unchanged, 1 if changed
    python3 scripts/check_openapi.py --update   # update .github/openapi.sha256
"""

import argparse
import hashlib
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

OPENAPI_URL = "https://osmundenergi.dk/docs/osmund-api/openapi.yaml"
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE_PATH = REPO_ROOT / ".github" / "openapi.sha256"

_VERSION_RE = re.compile(
    r"^info:\s*\n(?:[ \t]+.*\n)*?[ \t]+version:[ \t]*[\"']?([^\s\"'#]+)[\"']?",
    re.MULTILINE,
)


def compute_sha256(content: bytes) -> str:
    """Compute SHA-256 over LF-normalized bytes."""
    normalized = content.replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def extract_spec_version(content: bytes) -> str:
    """Extract `info.version` from OpenAPI YAML text without external YAML deps."""
    text = content.decode("utf-8", errors="replace").replace("\r\n", "\n")
    match = _VERSION_RE.search(text)
    return match.group(1) if match else "unknown"


def read_baseline_sha(baseline_path: Path) -> str | None:
    """Read the stored hex SHA-256 digest from the baseline file."""
    if not baseline_path.is_file():
        return None
    raw = baseline_path.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    return raw.split()[0].lower()


def write_baseline_sha(baseline_path: Path, sha256: str) -> None:
    """Write the SHA-256 digest in standard sha256sum format."""
    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    baseline_path.write_text(f"{sha256}  openapi.yaml\n", encoding="utf-8")


def fetch_openapi(url: str = OPENAPI_URL, *, timeout: int = 20) -> bytes:
    """Fetch the live OpenAPI YAML bytes."""
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/yaml, text/yaml, text/plain, */*",
            "User-Agent": "OsmundEnergyHomeAssistantPlugin-OpenAPI-Watch",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return bytes(response.read())


def _write_github_outputs(outputs: dict[str, str]) -> None:
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        return
    with Path(output_file).open("a", encoding="utf-8") as fh:
        for key, value in outputs.items():
            fh.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare the live Osmund OpenAPI YAML SHA-256 against baseline."
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Update the baseline SHA-256 file with the current live spec.",
    )
    parser.add_argument(
        "--github-output",
        action="store_true",
        help="Emit GITHUB_OUTPUT variables and exit 0 even when changed.",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE_PATH,
        help="Path to the stored SHA-256 baseline file.",
    )
    parser.add_argument(
        "--url",
        default=OPENAPI_URL,
        help="OpenAPI YAML URL to fetch.",
    )
    args = parser.parse_args()

    try:
        content = fetch_openapi(args.url)
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        print(f"Failed to fetch {args.url}: {err}", file=sys.stderr)
        return 2

    new_sha = compute_sha256(content)
    spec_version = extract_spec_version(content)

    if args.update:
        write_baseline_sha(args.baseline, new_sha)
        print(
            f"Updated {args.baseline} to {new_sha} (spec version: {spec_version})."
        )
        return 0

    old_sha = read_baseline_sha(args.baseline) or ""
    changed = old_sha != new_sha

    if args.github_output:
        _write_github_outputs(
            {
                "changed": "true" if changed else "false",
                "old_sha": old_sha or "none",
                "new_sha": new_sha,
                "spec_version": spec_version,
            }
        )

    if not changed:
        print(
            f"Osmund OpenAPI spec unchanged ({new_sha[:12]}, version {spec_version})."
        )
        return 0

    print(
        "Osmund OpenAPI spec changed!\n"
        f"  Baseline SHA-256: {old_sha or '(missing)'}\n"
        f"  Live SHA-256:     {new_sha}\n"
        f"  info.version:     {spec_version}\n"
        f"  URL:              {args.url}"
    )
    return 0 if args.github_output else 1


if __name__ == "__main__":
    raise SystemExit(main())
