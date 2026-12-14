"""Load public legal page content from adjacent Markdown files."""

from __future__ import annotations

from pathlib import Path

from neuromancers_network.core.seeds.markdown import ContentSourceError
from neuromancers_network.core.seeds.markdown import load_markdown_file
from neuromancers_network.core.seeds.markdown import optional_string
from neuromancers_network.core.seeds.markdown import require_string
from neuromancers_network.core.seeds.markdown import string_tuple

DEFAULT_DIR = Path(__file__).parent

LEGAL_FILES: dict[str, str] = {
    "care-provider-agreement": "care-provider-agreement.md",
    "privacy-policy": "privacy-policy.md",
    "safeguarding": "safeguarding.md",
    "terms": "terms.md",
}


def load_legal_page(slug: str, path: str | Path) -> dict:
    front_matter, body = load_markdown_file(path)
    source = str(path)
    file_slug = require_string(front_matter, "slug", source=source)
    if file_slug != slug:
        msg = f"{source} has slug {file_slug!r}, expected {slug!r}."
        raise ContentSourceError(msg)
    return {
        "slug": file_slug,
        "title": require_string(front_matter, "title", source=source),
        "audience": string_tuple(front_matter, "audience", source=source),
        "source": optional_string(front_matter, "source"),
        "body": body,
    }


def load_legal_pages(directory: str | Path = DEFAULT_DIR) -> dict[str, dict]:
    base = Path(directory)
    return {
        slug: load_legal_page(slug, base / filename)
        for slug, filename in LEGAL_FILES.items()
    }


__all__ = ["LEGAL_FILES", "load_legal_page", "load_legal_pages"]
