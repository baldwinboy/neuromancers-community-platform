"""Load the join-the-network seed content from the official YAML store."""

from __future__ import annotations

from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).with_name("content.yaml")


class JoinTheNetworkSeedError(ValueError):
    """Raised when the join-the-network seed file is missing or malformed."""


def load_join_the_network_seed(path: str | Path = DEFAULT_PATH) -> dict:  # noqa: C901
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        msg = f"Join-the-network seed file not found: {path}"
        raise JoinTheNetworkSeedError(
            msg,
        ) from exc
    except yaml.YAMLError as exc:
        msg = f"Join-the-network seed file is not valid YAML: {exc}"
        raise JoinTheNetworkSeedError(
            msg,
        ) from exc

    if not isinstance(raw, dict):
        msg = "Seed file must contain a mapping."
        raise JoinTheNetworkSeedError(msg)

    page = raw.get("page")
    if not isinstance(page, dict):
        msg = "Seed file needs a 'page' mapping."
        raise JoinTheNetworkSeedError(msg)

    if page.get("slug") != "join-the-network":
        msg = "page.slug must be 'join-the-network'."
        raise JoinTheNetworkSeedError(
            msg,
        )

    audience = page.get("audience")
    if audience != ["is_not_logged_in", "is_not_peer"]:
        msg = "page.audience must be ['is_not_logged_in', 'is_not_peer']."
        raise JoinTheNetworkSeedError(
            msg,
        )

    for key in ("before_html", "after_html"):
        if not isinstance(page.get(key), str) or not page[key].strip():
            msg = f"page.{key} must be non-empty HTML."
            raise JoinTheNetworkSeedError(
                msg,
            )

    button = page.get("button")
    if not isinstance(button, dict):
        msg = "page.button must be a mapping."
        raise JoinTheNetworkSeedError(msg)
    if button.get("text") != "Apply Now":
        msg = "page.button.text must be 'Apply Now'."
        raise JoinTheNetworkSeedError(msg)
    if button.get("page_slug") != "care-provider-application":
        msg = "page.button.page_slug must be 'care-provider-application'."
        raise JoinTheNetworkSeedError(
            msg,
        )

    return {"page": page}
