"""Single-field profile forms used by the atomised Profile tab."""

from __future__ import annotations

import functools
import json
import logging
from typing import TYPE_CHECKING
from typing import Any
from typing import ClassVar
from typing import cast
from urllib.error import URLError

from clientele.api import APIException
from django import forms
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.db.models import QuerySet
from django.forms import modelform_factory
from django.forms.fields import InvalidJSONInput
from django.http import Http404
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from wagtail_daisIE.widgets import DaisieAutocompleteSelectMultiple

from neuromancers_network.core.actions import require_authenticated
from neuromancers_network.core.validators import validate_image
from neuromancers_network.taxonomy.models import AllowedTag
from neuromancers_network.taxonomy.models import Country
from neuromancers_network.taxonomy.models import Language
from neuromancers_network.users.avatar import store_image
from neuromancers_network.users.models import UserProfile

if TYPE_CHECKING:
    from neuromancers_network.users.profile_sections import ProfileSection

logger = logging.getLogger(__name__)

MAX_PROFILE_PICTURE_BYTES = 5 * 1024 * 1024
MAX_NAMED_TEMPLATES = 50
MAX_TEMPLATE_NAME = 100
MAX_TEMPLATE_BODY = 5000


def validate_named_templates(value: object) -> None:
    """Validate the shape and bounds of a named-template JSON list."""
    if not isinstance(value, list):
        message = gettext("Templates must be a JSON list.")
        raise ValidationError(message)
    if len(value) > MAX_NAMED_TEMPLATES:
        message = gettext("At most %(count)s templates are allowed.") % {
            "count": MAX_NAMED_TEMPLATES,
        }
        raise ValidationError(message)

    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            message = gettext("Template %(index)s must be an object.") % {
                "index": index,
            }
            raise ValidationError(message)
        if set(item) - {"name", "body"}:
            message = gettext(
                "Template %(index)s may only contain name and body.",
            ) % {
                "index": index,
            }
            raise ValidationError(message)

        name = item.get("name")
        body = item.get("body")
        if not isinstance(name, str) or not name.strip():
            message = gettext("Template %(index)s needs a name.") % {
                "index": index,
            }
            raise ValidationError(message)
        if not isinstance(body, str):
            message = gettext("Template %(index)s needs a body.") % {
                "index": index,
            }
            raise ValidationError(message)
        if len(name) > MAX_TEMPLATE_NAME:
            message = gettext("Template %(index)s name is too long.") % {
                "index": index,
            }
            raise ValidationError(message)
        if len(body) > MAX_TEMPLATE_BODY:
            message = gettext("Template %(index)s body is too long.") % {
                "index": index,
            }
            raise ValidationError(message)


class NamedTemplatesField(forms.JSONField):
    """A JSON list editor that renders pretty-printed values."""

    def prepare_value(self, value):
        if isinstance(value, InvalidJSONInput):
            return value
        return json.dumps(value or [], indent=2, ensure_ascii=False)

    def to_python(self, value):
        value = super().to_python(value)
        if value in (None, ""):
            return []
        validate_named_templates(value)
        return value


class ProfileFieldForm(forms.ModelForm):
    """One model field rendered as its own form."""

    profile_section: ClassVar[ProfileSection]

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)
        self._configure_field()

    @property
    def _model_field_name(self) -> str:
        return self.profile_section.model_field or self.profile_section.field

    def _selected_ids(self, field_name: str) -> list[int]:
        if not self.instance or not self.instance.pk:
            return []
        manager = getattr(self.instance, field_name)
        return list(manager.values_list("pk", flat=True))

    def _configure_field(self) -> None:
        section = self.profile_section
        field_name = section.field

        if section.kind == "json":
            self.fields[field_name] = NamedTemplatesField(
                label=section.label,
                required=False,
            )
            return

        if field_name == "country":
            self.fields["country"] = forms.ChoiceField(
                required=False,
                label=section.label,
                choices=[("", _("Not set"))]
                + [(country.code, country.name) for country in Country.objects.all()],
            )
            return

        if field_name in {"languages", "countries", "tags"}:
            selected_ids = self._selected_ids(field_name)
            queryset: QuerySet[Any]
            if field_name == "countries":
                queryset = Country.objects.all()
            elif field_name == "tags":
                queryset = AllowedTag.objects.filter(
                    Q(is_active=True) | Q(pk__in=selected_ids),
                )
            else:
                queryset = Language.objects.filter(
                    Q(is_active=True) | Q(pk__in=selected_ids),
                )
            self.fields[field_name] = forms.ModelMultipleChoiceField(
                queryset=queryset,
                required=False,
                label=section.label,
                widget=DaisieAutocompleteSelectMultiple(
                    placeholder=section.label,
                ),
            )
            return

        if field_name == "default_terms":
            self.fields[field_name].widget = forms.Textarea(attrs={"rows": 6})

        self.fields[field_name].label = section.label

    def save(self, commit=True):  # noqa: FBT002 - required ModelForm signature
        model_field = self.instance._meta.get_field(  # noqa: SLF001
            self._model_field_name,
        )
        if model_field.many_to_many:
            instance = super().save(commit=False)
            if commit:
                instance.save(update_fields=["updated_at"])
                self.save_m2m()
            return instance

        instance = super().save(commit=False)
        if commit:
            instance.save(
                update_fields=[self._model_field_name, "updated_at"],
            )
        return instance


@functools.cache
def _form_class(section: ProfileSection) -> type[ProfileFieldForm]:
    model = apps.get_model(section.model)
    model_field = section.model_field or section.field
    form_class = cast(
        "type[ProfileFieldForm]",
        modelform_factory(
            model,
            form=ProfileFieldForm,
            fields=(model_field,),
        ),
    )
    form_class.profile_section = section
    return form_class


def _instance_for(section: ProfileSection, user):
    if section.model == "users.UserProfile":
        profile, _created = UserProfile.objects.get_or_create(user=user)
        return profile
    peer_profile = getattr(user, "peer_profile", None)
    if peer_profile is None:
        raise Http404
    return peer_profile


def build_profile_form(
    section: ProfileSection,
    request,
    data=None,
    files=None,
):
    """Return the single form for *section* bound to the authenticated user."""
    user = require_authenticated(request)

    if section.kind == "image":
        profile, _created = UserProfile.objects.get_or_create(user=user)
        return ProfilePictureForm(
            data,
            files,
            request=request,
            profile=profile,
        )

    instance = _instance_for(section, user)
    form_class = _form_class(section)
    return form_class(data, files, instance=instance, request=request)


class ProfilePictureForm(forms.Form):
    """Upload or replace the authenticated user's avatar."""

    profile_picture = forms.ImageField(
        label=_("Profile picture"),
        validators=[validate_image],
    )

    def __init__(self, *args, request, profile, **kwargs):
        self.request = request
        self.profile = profile
        super().__init__(*args, **kwargs)

    def clean_profile_picture(self):
        file = self.cleaned_data["profile_picture"]
        size = getattr(file, "size", 0) or 0
        if size > MAX_PROFILE_PICTURE_BYTES:
            message = _("Profile pictures must be 5 MB or smaller.")
            raise ValidationError(message)

        try:
            store_image(
                page=None,
                form=self,
                field=self.fields["profile_picture"],
                file=file,
                request=self.request,
            )
        except (APIException, OSError, URLError) as exc:
            logger.warning(
                "Avatar upload failed for user_id=%s size=%s error=%s",
                getattr(self.request.user, "pk", None),
                size,
                type(exc).__name__,
            )
            message = _("Could not upload your picture. Please try again.")
            raise ValidationError(message) from None

        self.profile.refresh_from_db(
            fields=[
                "profile_picture_url",
                "profile_picture_getpronto_id",
            ],
        )
        return file

    @property
    def avatar_url(self) -> str:
        return self.profile.profile_picture_url

    def save(self):
        return self.profile
