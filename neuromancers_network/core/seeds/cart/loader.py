"""Load the code-owned cart page body (CART-1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATH = Path(__file__).with_name("content.yaml")

_BLOCK_TYPES = frozenset({"header", "text", "feed", "action"})


class CartSeedError(ValueError):
    """Raised when the cart seed file is missing or malformed."""


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        message = f"{where} must be a mapping."
        raise CartSeedError(message)
    return value


def _text(value: Any, where: str) -> str:
    text = str(value or "").strip()
    if not text:
        message = f"{where} must be a non-empty string."
        raise CartSeedError(message)
    return text


def load_cart_seed(path: str | Path = DEFAULT_PATH) -> dict[str, Any]:
    """Read and validate the cart content file."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        message = f"Cart seed file not found: {path}"
        raise CartSeedError(message) from exc
    except yaml.YAMLError as exc:
        message = f"Cart seed file is not valid YAML: {exc}"
        raise CartSeedError(message) from exc

    root = _mapping(raw, "root")
    raw_blocks = root.get("blocks")
    if not isinstance(raw_blocks, list):
        message = "blocks must be a list."
        raise CartSeedError(message)

    blocks: list[dict[str, Any]] = []
    for index, item in enumerate(raw_blocks):
        where = f"blocks[{index}]"
        block = _mapping(item, where)
        block_type = _text(block.get("type"), f"{where}.type")
        if block_type not in _BLOCK_TYPES:
            message = f"{where} has unknown block type {block_type!r}."
            raise CartSeedError(message)

        if block_type in {"header", "text"}:
            blocks.append({"type": block_type, "text": _text(block.get("text"), where)})
        elif block_type == "feed":
            blocks.append({"type": "feed", "feed": _text(block.get("feed"), where)})
        else:
            blocks.append(
                {
                    "type": "action",
                    "action": _text(block.get("action"), where),
                    "button_text": _text(block.get("button_text"), where),
                    "audience": _text(block.get("audience"), where),
                },
            )
    return {"blocks": blocks}
