"""Keep the manually pinned Tailwind and daisyUI artefacts current.

The Go sidecar downloads the official Tailwind CLI and daisyUI's plugin bundles
directly, so Dependabot cannot track them. This script reads the pins from the
two Go Dockerfiles, resolves the latest GitHub releases, and rewrites both files
plus the documentation block.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.request import Request
from urllib.request import urlopen

DOCKERFILES = (
    Path("compose/local/go/Dockerfile"),
    Path("compose/production/go/Dockerfile"),
)
DOCS = Path("docs/infra/deployment-pipeline.md")

PIN_KEYS = (
    "TAILWIND_VERSION",
    "TAILWIND_X64_SHA256",
    "TAILWIND_ARM64_SHA256",
    "DAISYUI_VERSION",
    "DAISYUI_MJS_SHA256",
    "DAISYUI_THEME_MJS_SHA256",
)
PIN_RE = re.compile(
    rf"^ARG ({'|'.join(PIN_KEYS)})=(.+)$",
    re.MULTILINE,
)
DOC_BLOCK_RE = re.compile(
    r"<!-- pinned-artifacts:start -->.*?<!-- pinned-artifacts:end -->",
    re.DOTALL,
)

TAILWIND_RELEASE = (
    "https://api.github.com/repos/tailwindlabs/tailwindcss/releases/latest"
)
DAISYUI_RELEASE = "https://api.github.com/repos/saadeghi/daisyui/releases/latest"


def _get_json(url: str) -> dict[str, Any]:
    request = Request(  # noqa: S310 - fixed api.github.com URL
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "neuromancers-pin-updater",
        },
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=30) as response:  # noqa: S310
        payload = json.load(response)
    if not isinstance(payload, dict):
        message = f"Unexpected GitHub response for {url}"
        raise SystemExit(message)
    return payload


def _asset_digest(release: dict[str, Any], name: str) -> str:
    for asset in release.get("assets", []):
        if not isinstance(asset, dict) or asset.get("name") != name:
            continue
        digest = asset.get("digest")
        if not isinstance(digest, str) or not digest.startswith("sha256:"):
            message = f"Release asset {name!r} has no sha256 digest"
            raise SystemExit(message)
        return digest.removeprefix("sha256:")
    message = f"Release asset {name!r} is missing"
    raise SystemExit(message)


def resolve_pins() -> dict[str, str]:
    """Return the latest Tailwind and daisyUI pins."""
    tailwind = _get_json(TAILWIND_RELEASE)
    daisyui = _get_json(DAISYUI_RELEASE)
    return {
        "TAILWIND_VERSION": str(tailwind["tag_name"]).removeprefix("v"),
        "TAILWIND_X64_SHA256": _asset_digest(tailwind, "tailwindcss-linux-x64"),
        "TAILWIND_ARM64_SHA256": _asset_digest(tailwind, "tailwindcss-linux-arm64"),
        "DAISYUI_VERSION": str(daisyui["tag_name"]).removeprefix("v"),
        "DAISYUI_MJS_SHA256": _asset_digest(daisyui, "daisyui.mjs"),
        "DAISYUI_THEME_MJS_SHA256": _asset_digest(daisyui, "daisyui-theme.mjs"),
    }


def read_pins(path: Path) -> dict[str, str]:
    """Read the six pins from one Dockerfile."""
    text = path.read_text(encoding="utf-8")
    pins = dict(PIN_RE.findall(text))
    missing = [key for key in PIN_KEYS if key not in pins]
    if missing:
        message = f"{path} is missing pins: {', '.join(missing)}"
        raise SystemExit(message)
    return pins


def _replace_pins(text: str, pins: dict[str, str]) -> str:
    for key in PIN_KEYS:
        text = re.sub(
            rf"^ARG {key}=.*$",
            f"ARG {key}={pins[key]}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    return text


def _render_docs(pins: dict[str, str]) -> str:
    return "\n".join(
        [
            "<!-- pinned-artifacts:start -->",
            "| Component | Version | SHA-256 |",
            "|---|---|---|",
            (
                f"| Tailwind CLI (linux-x64) | {pins['TAILWIND_VERSION']} "
                f"| `{pins['TAILWIND_X64_SHA256']}` |"
            ),
            (
                f"| Tailwind CLI (linux-arm64) | {pins['TAILWIND_VERSION']} "
                f"| `{pins['TAILWIND_ARM64_SHA256']}` |"
            ),
            (
                f"| daisyUI plugin (`daisyui.mjs`) | {pins['DAISYUI_VERSION']} "
                f"| `{pins['DAISYUI_MJS_SHA256']}` |"
            ),
            (
                f"| daisyUI theme plugin (`daisyui-theme.mjs`) "
                f"| {pins['DAISYUI_VERSION']} "
                f"| `{pins['DAISYUI_THEME_MJS_SHA256']}` |"
            ),
            "<!-- pinned-artifacts:end -->",
        ],
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report whether updates are available without writing files.",
    )
    args = parser.parse_args()

    local = read_pins(DOCKERFILES[0])
    production = read_pins(DOCKERFILES[1])
    if local != production:
        message = (
            "The local and production Go Dockerfile pins differ; reconcile them first."
        )
        raise SystemExit(message)

    pins = resolve_pins()
    if args.check:
        if local == pins:
            sys.stdout.write("Pins are current.\n")
            return 0
        sys.stdout.write("Pinned artefact updates are available.\n")
        return 1

    for path in DOCKERFILES:
        path.write_text(
            _replace_pins(path.read_text(encoding="utf-8"), pins),
            encoding="utf-8",
        )

    docs = DOCS.read_text(encoding="utf-8")
    if not DOC_BLOCK_RE.search(docs):
        message = f"{DOCS} has no pinned-artifacts block"
        raise SystemExit(message)
    DOCS.write_text(
        DOC_BLOCK_RE.sub(lambda _match: _render_docs(pins), docs, count=1),
        encoding="utf-8",
    )
    sys.stdout.write("Updated pinned artefacts.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
