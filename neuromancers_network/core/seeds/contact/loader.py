"""Load contact page content and field definitions."""

from __future__ import annotations

from pathlib import Path

from neuromancers_network.core.seeds.markdown import ContentSourceError
from neuromancers_network.core.seeds.markdown import load_markdown_file
from neuromancers_network.core.seeds.markdown import optional_string
from neuromancers_network.core.seeds.markdown import require_string
from neuromancers_network.core.seeds.markdown import string_tuple

DEFAULT_PATH = Path(__file__).with_name("content.md")


def _fields(raw: object, source: str) -> list[dict]:
    if not isinstance(raw, list):
        msg = f"{source} needs a 'fields' list."
        raise ContentSourceError(msg)
    fields = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            msg = f"{source} fields[{index}] must be a mapping."
            raise ContentSourceError(msg)
        name = require_string(item, "name", source=f"{source} fields[{index}]")
        if name in seen:
            msg = f"{source} duplicates field {name!r}."
            raise ContentSourceError(msg)
        seen.add(name)
        choices = item.get("choices") or []
        if not isinstance(choices, list):
            msg = f"{source} fields[{index}].choices must be a list."
            raise ContentSourceError(msg)
        fields.append(
            {
                "name": name,
                "label": require_string(item, "label", source=source),
                "type": require_string(item, "type", source=source),
                "required": bool(item.get("required", False)),
                "model_field": str(item.get("model_field") or ""),
                "choices": [str(choice) for choice in choices],
            },
        )
    return fields


def load_contact_seed(path: str | Path = DEFAULT_PATH) -> dict:
    """Read and validate the contact page content and fields."""
    front_matter, body = load_markdown_file(path)
    source = str(path)
    return {
        "slug": require_string(front_matter, "slug", source=source),
        "title": require_string(front_matter, "title", source=source),
        "audience": string_tuple(front_matter, "audience", source=source),
        "source": optional_string(front_matter, "source"),
        "body": body,
        "fields": _fields(front_matter.get("fields"), source),
    }


__all__ = ["load_contact_seed"]
