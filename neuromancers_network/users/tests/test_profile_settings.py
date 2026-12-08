"""Tests for atomised profile settings forms and the settings endpoint."""

from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import patch

import pytest
from clientele.api import APIException
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.urls import reverse
from PIL import Image

from neuromancers_network.peers.models import PeerProfile
from neuromancers_network.taxonomy.tests.factories import AllowedTagFactory
from neuromancers_network.taxonomy.tests.factories import CountryFactory
from neuromancers_network.taxonomy.tests.factories import LanguageFactory
from neuromancers_network.users.models import UserProfile
from neuromancers_network.users.profile_forms import NamedTemplatesField
from neuromancers_network.users.profile_forms import build_profile_form
from neuromancers_network.users.profile_forms import validate_named_templates
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS_BY_KEY
from neuromancers_network.users.tests.factories import PeerProfileFactory
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

HTTP_OK = 200
HTTP_FOUND = 302
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404


def _request(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


def _url(key):
    return reverse("settings:section", kwargs={"key": key})


def _image(name="avatar.png") -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (1, 1), color=(255, 0, 0)).save(buffer, format="PNG")
    return SimpleUploadedFile(
        name,
        buffer.getvalue(),
        content_type="image/png",
    )


@pytest.fixture
def user():
    return UserFactory()


@pytest.fixture
def peer_user():
    user = UserFactory()
    PeerProfileFactory(user=user)
    return user


def test_every_field_form_has_exactly_one_field(user, peer_user):
    for section in PROFILE_SECTIONS:
        if section.kind != "field":
            continue
        owner = peer_user if section.model == "peers.PeerProfile" else user
        form = build_profile_form(section, _request(owner))
        assert len(form.fields) == 1, section.key


def test_scalar_save_uses_update_fields(user):
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.bio = "Old"
    profile.save(update_fields=["bio", "updated_at"])
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.bio"]
    form = build_profile_form(section, _request(user), data={"bio": "New"})
    assert form.is_valid()

    with patch.object(UserProfile, "save", autospec=True) as save:
        form.save()
        assert save.call_args.kwargs["update_fields"] == [
            "bio",
            "updated_at",
        ]


def test_boolean_field_saves(user):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.show_calendar"]
    form = build_profile_form(
        section,
        _request(user),
        data={"show_calendar": "on"},
    )
    assert form.is_valid()
    form.save()
    profile = UserProfile.objects.get(user=user)
    assert profile.show_calendar is True


def test_choice_field_saves(user):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.visibility"]
    form = build_profile_form(
        section,
        _request(user),
        data={"visibility": "private"},
    )
    assert form.is_valid()
    form.save()
    assert UserProfile.objects.get(user=user).visibility == "private"


def test_country_has_blank_not_set_choice(user):
    CountryFactory(code="GB", name="United Kingdom")
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.country"]
    form = build_profile_form(section, _request(user))
    choices = list(form.fields["country"].choices)
    assert ("", "Not set") in choices


def test_country_can_be_cleared(user):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.country"]
    form = build_profile_form(
        section,
        _request(user),
        data={"country": ""},
    )
    assert form.is_valid()
    form.save()
    assert UserProfile.objects.get(user=user).country == ""


def test_languages_save_through_m2m(user):
    language = LanguageFactory()
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.languages"]
    form = build_profile_form(
        section,
        _request(user),
        data={"languages": [str(language.pk)]},
    )
    assert form.is_valid()
    form.save()
    profile = UserProfile.objects.get(user=user)
    assert list(profile.languages.all()) == [language]


def test_selected_inactive_language_is_preserved(user):
    inactive = LanguageFactory(is_active=False)
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.languages.set([inactive])
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.languages"]
    form = build_profile_form(
        section,
        _request(user),
        data={"languages": [str(inactive.pk)]},
    )
    assert form.is_valid()
    form.save()
    assert list(profile.languages.all()) == [inactive]


def test_new_inactive_language_is_rejected(user):
    inactive = LanguageFactory(is_active=False)
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.languages"]
    form = build_profile_form(
        section,
        _request(user),
        data={"languages": [str(inactive.pk)]},
    )
    assert not form.is_valid()
    assert "languages" in form.errors


def test_tags_save_through_taggable_manager(peer_user):
    tag = AllowedTagFactory()
    section = PROFILE_SECTIONS_BY_KEY["settings.peer_profile.tags"]
    form = build_profile_form(
        section,
        _request(peer_user),
        data={"tags": [str(tag.pk)]},
    )
    assert form.is_valid()
    form.save()
    profile = PeerProfile.objects.get(user=peer_user)
    assert list(profile.tags.names()) == [tag.name]


def test_peer_section_returns_404_for_non_provider(client, user):
    client.force_login(user)
    response = client.get(_url("settings.peer_profile.bio"))
    assert response.status_code == HTTP_NOT_FOUND


def test_unknown_key_returns_404(client, user):
    client.force_login(user)
    response = client.get(_url("settings.user_profile.unknown"))
    assert response.status_code == HTTP_NOT_FOUND


def test_anonymous_access_is_denied(client):
    response = client.get(_url("settings.user_profile.bio"))
    assert response.status_code == HTTP_FORBIDDEN


def test_htmx_post_returns_saved_fragment(client, user):
    client.force_login(user)
    response = client.post(
        _url("settings.user_profile.bio"),
        {"bio": "New bio"},
        HTTP_HX_REQUEST="true",
    )
    assert response.status_code == HTTP_OK
    assert "Your settings have been saved." in response.content.decode()
    assert UserProfile.objects.get(user=user).bio == "New bio"


def test_non_htmx_post_redirects_with_message(client, user):
    client.force_login(user)
    response = client.post(
        _url("settings.user_profile.bio"),
        {"bio": "Redirected bio"},
        HTTP_REFERER="/dashboard/",
    )
    assert response.status_code == HTTP_FOUND
    assert response["Location"] == "/dashboard/"
    assert UserProfile.objects.get(user=user).bio == "Redirected bio"


def test_posting_one_field_does_not_change_other_fields(user):
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.access_needs = "Keep me"
    profile.visibility = "private"
    profile.save(update_fields=["access_needs", "visibility", "updated_at"])
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.bio"]
    form = build_profile_form(
        section,
        _request(user),
        data={"bio": "Only bio"},
    )
    assert form.is_valid()
    form.save()
    profile.refresh_from_db()
    assert profile.bio == "Only bio"
    assert profile.access_needs == "Keep me"
    assert profile.visibility == "private"


def test_named_templates_prepare_value_is_pretty_json():
    field = NamedTemplatesField()
    value = field.prepare_value([{"name": "A", "body": "B"}])
    assert '"name": "A"' in value
    assert "\n" in value


def test_valid_named_templates_round_trip(user):
    payload = [{"name": "A", "body": "B"}]
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.access_needs_templates"]
    form = build_profile_form(
        section,
        _request(user),
        data={"access_needs_templates": json.dumps(payload)},
    )
    assert form.is_valid()
    form.save()
    assert UserProfile.objects.get(user=user).access_needs_templates == payload


def test_empty_named_templates_clear_to_list(user):
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.access_needs_templates = [{"name": "Old", "body": "Body"}]
    profile.save(update_fields=["access_needs_templates", "updated_at"])
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.access_needs_templates"]
    form = build_profile_form(
        section,
        _request(user),
        data={"access_needs_templates": ""},
    )
    assert form.is_valid()
    form.save()
    assert UserProfile.objects.get(user=user).access_needs_templates == []


def test_malformed_json_errors_and_writes_nothing(user):
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.access_needs_templates = [{"name": "Keep", "body": "Body"}]
    profile.save(update_fields=["access_needs_templates", "updated_at"])
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.access_needs_templates"]
    form = build_profile_form(
        section,
        _request(user),
        data={"access_needs_templates": "{"},
    )
    assert not form.is_valid()
    assert "access_needs_templates" in form.errors
    assert UserProfile.objects.get(user=user).access_needs_templates == [
        {"name": "Keep", "body": "Body"},
    ]


@pytest.mark.parametrize(
    "value",
    [
        {"name": "A", "body": "B"},
        ["not-an-object"],
        [{"name": "A"}],
        [{"name": 1, "body": "B"}],
        [{"name": " ", "body": "B"}],
        [{"name": "A", "body": "B", "extra": "C"}],
        [{"name": "A", "body": "B"}] * 51,
        [{"name": "A" * 101, "body": "B"}],
        [{"name": "A", "body": "B" * 5001}],
    ],
)
def test_invalid_named_templates_are_rejected(value):
    with pytest.raises(ValidationError):
        validate_named_templates(value)


def test_peer_terms_editor_is_404_for_non_provider(client, user):
    client.force_login(user)
    response = client.get(_url("settings.peer_profile.terms_templates"))
    assert response.status_code == HTTP_NOT_FOUND


def test_picture_form_has_one_field(user):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    form = build_profile_form(section, _request(user))
    assert list(form.fields) == ["profile_picture"]


def test_valid_png_upload_updates_url(user, monkeypatch):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    profile, _created = UserProfile.objects.get_or_create(user=user)

    def fake_store_image(*, page, form, field, file, request):
        form.profile.profile_picture_url = "https://img.example/new"
        form.profile.save(
            update_fields=["profile_picture_url", "updated_at"],
        )
        return form.profile.profile_picture_url

    monkeypatch.setattr(
        "neuromancers_network.users.profile_forms.store_image",
        fake_store_image,
    )
    form = build_profile_form(
        section,
        _request(user),
        data={},
        files={"profile_picture": _image()},
    )
    assert form.is_valid()
    form.save()
    profile.refresh_from_db()
    assert profile.profile_picture_url == "https://img.example/new"


def test_store_image_receives_request(user, monkeypatch):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    captured = {}

    def fake_store_image(*, page, form, field, file, request):
        captured["request"] = request
        return "https://img.example/new"

    monkeypatch.setattr(
        "neuromancers_network.users.profile_forms.store_image",
        fake_store_image,
    )
    request = _request(user)
    form = build_profile_form(
        section,
        request,
        data={},
        files={"profile_picture": _image()},
    )
    assert form.is_valid()
    assert captured["request"] is request


def test_non_image_is_rejected(user):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    form = build_profile_form(
        section,
        _request(user),
        data={},
        files={
            "profile_picture": SimpleUploadedFile(
                "avatar.txt",
                b"not an image",
                content_type="text/plain",
            ),
        },
    )
    assert not form.is_valid()
    assert "profile_picture" in form.errors


def test_oversized_file_is_rejected(user, monkeypatch):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    monkeypatch.setattr(
        "neuromancers_network.users.profile_forms.MAX_PROFILE_PICTURE_BYTES",
        10,
    )
    form = build_profile_form(
        section,
        _request(user),
        data={},
        files={"profile_picture": _image()},
    )
    assert not form.is_valid()
    assert "profile_picture" in form.errors


def test_api_exception_is_user_safe_and_leaves_url(user, monkeypatch):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    profile, _created = UserProfile.objects.get_or_create(user=user)
    profile.profile_picture_url = "https://img.example/old"
    profile.save(update_fields=["profile_picture_url", "updated_at"])

    def fake_store_image(**_kwargs):
        raise APIException(response=None, reason="boom")

    monkeypatch.setattr(
        "neuromancers_network.users.profile_forms.store_image",
        fake_store_image,
    )
    form = build_profile_form(
        section,
        _request(user),
        data={},
        files={"profile_picture": _image()},
    )
    assert not form.is_valid()
    assert "Could not upload" in str(form.errors["profile_picture"])
    profile.refresh_from_db()
    assert profile.profile_picture_url == "https://img.example/old"


def test_htmx_picture_post_returns_new_url(client, user, monkeypatch):
    section = PROFILE_SECTIONS_BY_KEY["settings.user_profile.profile_picture"]
    client.force_login(user)

    def fake_store_image(*, page, form, field, file, request):
        form.profile.profile_picture_url = "https://img.example/new"
        form.profile.save(
            update_fields=["profile_picture_url", "updated_at"],
        )
        return form.profile.profile_picture_url

    monkeypatch.setattr(
        "neuromancers_network.users.profile_forms.store_image",
        fake_store_image,
    )
    response = client.post(
        _url(section.key),
        {"profile_picture": _image()},
        HTTP_HX_REQUEST="true",
    )
    assert response.status_code == HTTP_OK
    assert "https://img.example/new" in response.content.decode()
