from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATH = Path(__file__).with_name("content.yaml")

# TODO(SEED-7): replace with the final public terms URL when BRAND-4 lands.
CARE_PROVIDER_TERMS_URL = "/care-provider-agreement/"
# TODO(SEED-7): confirm the support mailbox before launch.
PEER_APPLICATION_SUPPORT_EMAIL = "support@ourcarenetwork.org"

_FIELD_TYPES = frozenset(
    {
        "singleline",
        "multiline",
        "email",
        "date",
        "radio",
        "checkboxes",
        "checkbox",
        "select",
        "attachments",
        "document",
        "image",
    },
)


class PeerApplicationSeedError(ValueError):
    """Raised when the peer application seed file is missing or malformed."""


def _interpolate(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("{{ terms_url }}", CARE_PROVIDER_TERMS_URL).replace(
            "{{ support_email }}",
            PEER_APPLICATION_SUPPORT_EMAIL,
        )
    if isinstance(value, list):
        return [_interpolate(item) for item in value]
    if isinstance(value, dict):
        return {key: _interpolate(item) for key, item in value.items()}
    return value


def _mapping(value: Any, where: str) -> dict:
    if not isinstance(value, dict):
        msg = f"{where} must be a mapping."
        raise PeerApplicationSeedError(msg)
    return value


def _list(value: Any, where: str) -> list:
    if not isinstance(value, list):
        msg = f"{where} must be a list."
        raise PeerApplicationSeedError(msg)
    return value


def _non_empty(value: Any, where: str, key: str) -> str:
    text = value.get(key) if isinstance(value, dict) else None
    if not isinstance(text, str) or not text.strip():
        msg = f"{where} needs a non-empty '{key}'."
        raise PeerApplicationSeedError(
            msg,
        )
    return text.strip()


def _fields(raw: Any) -> list[dict]:
    fields = _list(raw, "application.fields")
    seen: set[str] = set()
    result = []
    for index, item in enumerate(fields):
        where = f"application.fields[{index}]"
        field = _mapping(item, where)
        name = _non_empty(field, where, "name")
        if name in seen:
            msg = f"{where} duplicates field name {name!r}."
            raise PeerApplicationSeedError(
                msg,
            )
        seen.add(name)

        field_type = _non_empty(field, where, "type")
        if field_type not in _FIELD_TYPES:
            msg = f"{where} has unknown field type {field_type!r}."
            raise PeerApplicationSeedError(
                msg,
            )

        choices = field.get("choices") or []
        if not isinstance(choices, list):
            msg = f"{where}.choices must be a list."
            raise PeerApplicationSeedError(
                msg,
            )

        result.append(
            {
                "name": name,
                "label": _non_empty(field, where, "label"),
                "type": field_type,
                "required": bool(field.get("required", False)),
                "help_text": str(field.get("help_text", "")),
                "choices": [str(choice) for choice in choices],
            },
        )
    return result


def _blocks(raw: Any, where: str) -> list[dict]:
    blocks = _list(raw, where)
    result = []
    for index, item in enumerate(blocks):
        block_where = f"{where}[{index}]"
        block = _mapping(item, block_where)
        block_type = _non_empty(block, block_where, "type")
        if block_type not in {"header", "text", "fields", "feed", "action_form"}:
            msg = f"{block_where} has unknown block type {block_type!r}."
            raise PeerApplicationSeedError(
                msg,
            )
        result.append(block)
    return result


def _sections(raw: Any, field_names: set[str]) -> list[dict]:
    sections = _list(raw, "application.sections")
    result = []
    for index, item in enumerate(sections):
        where = f"application.sections[{index}]"
        section = _mapping(item, where)
        blocks = _blocks(section.get("blocks"), f"{where}.blocks")
        for block in blocks:
            if block["type"] != "fields":
                continue
            names = block.get("names")
            if not isinstance(names, list):
                msg = f"{where}.fields.names must be a list."
                raise PeerApplicationSeedError(msg)
            unknown = [name for name in names if name not in field_names]
            if unknown:
                msg = f"{where} references unknown fields: {unknown!r}."
                raise PeerApplicationSeedError(msg)
        result.append(
            {
                "audience": _non_empty(section, where, "audience"),
                "blocks": blocks,
            },
        )
    return result


def load_peer_application_seed(path: str | Path = DEFAULT_PATH) -> dict:
    """Read, validate, and interpolate the peer application seed."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        msg = f"Peer application seed file not found: {path}"
        raise PeerApplicationSeedError(
            msg,
        ) from exc
    except yaml.YAMLError as exc:
        msg = f"Peer application seed file is not valid YAML: {exc}"
        raise PeerApplicationSeedError(
            msg,
        ) from exc

    raw = _interpolate(raw)
    root = _mapping(raw, "root")
    application = _mapping(root.get("application"), "application")
    success = _mapping(root.get("success_page"), "success_page")
    fields = _fields(application.get("fields"))
    field_names = {field["name"] for field in fields}

    application_spec = {
        "slug": _non_empty(application, "application", "slug"),
        "title": _non_empty(application, "application", "title"),
        "submit_label": _non_empty(application, "application", "submit_label"),
        "audience": [
            str(value)
            for value in _list(application.get("audience"), "application.audience")
        ],
        "audience_denied": _non_empty(
            application,
            "application",
            "audience_denied",
        ),
        "audience_denied_destination": _non_empty(
            application,
            "application",
            "audience_denied_destination",
        ),
        "intro": _blocks(application.get("intro"), "application.intro"),
        "fields": fields,
        "sections": _sections(application.get("sections"), field_names),
    }

    success_spec = {
        "slug": _non_empty(success, "success_page", "slug"),
        "title": _non_empty(success, "success_page", "title"),
        "blocks": _blocks(success.get("blocks"), "success_page.blocks"),
    }

    return {
        "application": application_spec,
        "success_page": success_spec,
    }
