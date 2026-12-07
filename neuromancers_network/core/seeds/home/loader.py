"""Load the home page seed content from the adjacent Markdown file."""

from __future__ import annotations

from pathlib import Path

from neuromancers_network.core.seeds.markdown import ContentSourceError
from neuromancers_network.core.seeds.markdown import load_markdown_file
from neuromancers_network.core.seeds.markdown import optional_string
from neuromancers_network.core.seeds.markdown import require_string
from neuromancers_network.core.seeds.markdown import string_tuple

DEFAULT_PATH = Path(__file__).with_name("content.md")


def load_home_seed(path: str | Path = DEFAULT_PATH) -> dict:
    """Read and validate the home page content."""
    front_matter, body = load_markdown_file(path)
    source = str(path)
    if not body.strip():
        msg = f"{source} needs a non-empty body."
        raise ContentSourceError(msg)
    return {
        "slug": require_string(front_matter, "slug", source=source),
        "title": require_string(front_matter, "title", source=source),
        "audience": string_tuple(front_matter, "audience", source=source),
        "source": optional_string(front_matter, "source"),
        "body": body,
    }


__all__ = ["load_home_seed"]
