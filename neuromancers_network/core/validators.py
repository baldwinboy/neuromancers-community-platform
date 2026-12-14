"""Upload validators for admin-authored daisIE form pages.

The daisIE form-field registry runs ``validators`` once per uploaded file and
``collection_validators`` once on the whole value. These helpers are referenced
by dotted path from ``WAGTAIL_DAISIE_FORM_FIELD_TYPES``; the package itself
ships no validators.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from django.core.files.uploadedfile import UploadedFile

MAX_FORM_UPLOAD_BYTES = 10 * 1024 * 1024
BLOCKED_UPLOAD_SUFFIXES = frozenset(
    {".html", ".htm", ".svg", ".js", ".mjs", ".php", ".exe", ".sh"},
)


def validate_document(file: UploadedFile) -> None:
    """Validate a document upload by extension and size."""
    if file is None:
        return
    size = getattr(file, "size", 0) or 0
    if size > MAX_FORM_UPLOAD_BYTES:
        raise ValidationError(_("Uploads must be 10 MB or smaller."))
    suffix = PurePosixPath(getattr(file, "name", "") or "").suffix.lower()
    if suffix in BLOCKED_UPLOAD_SUFFIXES:
        raise ValidationError(_("That file type is not allowed."))
    allowed = {
        f".{extension.lower()}"
        for extension in getattr(settings, "WAGTAILDOCS_EXTENSIONS", [])
    }
    if allowed and suffix not in allowed:
        raise ValidationError(_("That file type is not allowed."))


def validate_attachments(files) -> None:
    """Validate a collection of document uploads."""
    total = 0
    for file in files or []:
        validate_document(file)
        total += getattr(file, "size", 0) or 0
    if total > MAX_FORM_UPLOAD_BYTES:
        raise ValidationError(_("Attachments must total 10 MB or smaller."))


def validate_image(file: UploadedFile) -> None:
    """Reject anything Pillow cannot open as an image.

    Used as a per-file validator. It imposes no size or dimension limits — those
    are left to the admin to configure on the field type.
    """
    from PIL import Image  # noqa: PLC0415

    try:
        image = Image.open(file)
        image.verify()
    except (OSError, ValueError) as exc:
        message = _("Upload a valid image file.")
        raise ValidationError(message) from exc
    finally:
        file.seek(0)
