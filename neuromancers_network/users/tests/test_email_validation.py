"""Email address validation policy tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from allauth.core.context import request_context
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import RequestFactory
from django.test import override_settings

from neuromancers_network.users.forms import AddEmailForm
from neuromancers_network.users.forms import UserEditForm
from neuromancers_network.users.forms import UserSignupForm
from neuromancers_network.users.models import User
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

VALID_PASSWORD = "s3cret-Passw0rd!"  # noqa: S105
BIRTH_DATE = "1990-01-02"


def signup_data(**overrides):
    data = {
        "username": "newcomer",
        "email": "newcomer@example.com",
        "email2": "newcomer@example.com",
        "password1": VALID_PASSWORD,
        "password2": VALID_PASSWORD,
        "name": "New Comer",
        "date_of_birth": BIRTH_DATE,
        "accepted_tos": True,
    }
    data.update(overrides)
    return data


def signup_request():
    request = RequestFactory().get("/")
    SessionMiddleware(lambda r: None).process_request(request)
    MessageMiddleware(lambda r: None).process_request(request)
    return request


def test_signup_rejects_disposable_email():
    form = UserSignupForm(
        data=signup_data(
            email="user@mailinator.com",
            email2="user@mailinator.com",
        ),
    )

    assert not form.is_valid()
    assert "email" in form.errors
    assert "Disposable" in form.errors["email"][0]


def test_signup_rejects_provider_typo():
    with patch(
        "django_email_validators.validators.get_mx_hosts",
        return_value=[],
    ):
        form = UserSignupForm(
            data=signup_data(email="user@gmail.co", email2="user@gmail.co"),
        )

    assert not form.is_valid()
    assert "Did you mean" in form.errors["email"][0]


@override_settings(EMAIL_VALIDATION_CHECK_MX=True)
def test_signup_rejects_missing_mx_when_enabled():
    with patch(
        "django_email_validators.validators.get_mx_hosts",
        return_value=[],
    ):
        form = UserSignupForm(
            data=signup_data(email="user@example.com", email2="user@example.com"),
        )

    assert not form.is_valid()
    assert "deliverable" in form.errors["email"][0]


def test_dot_variant_signup_is_enumeration_safe():
    UserFactory(email="user@gmail.com")
    form = UserSignupForm(
        data=signup_data(email="us.er@gmail.com", email2="us.er@gmail.com"),
    )

    assert form.is_valid(), form.errors
    assert form.account_already_exists is True

    request = signup_request()
    with request_context(request):
        user, _response = form.try_save(request)

    assert user is None
    assert not User.objects.filter(email__iexact="us.er@gmail.com").exists()
    assert any(message.to == ["us.er@gmail.com"] for message in mail.outbox)


def test_subaddress_variant_signup_is_enumeration_safe():
    UserFactory(email="user@example.com")
    form = UserSignupForm(
        data=signup_data(email="user+tag@example.com", email2="user+tag@example.com"),
    )

    assert form.is_valid(), form.errors
    assert form.account_already_exists is True

    request = signup_request()
    with request_context(request):
        user, _response = form.try_save(request)

    assert user is None
    assert not User.objects.filter(email__iexact="user+tag@example.com").exists()
    assert any(message.to == ["user+tag@example.com"] for message in mail.outbox)


def test_admin_edit_allows_same_email():
    user = UserFactory(email="user@example.com")
    form = UserEditForm(
        data={
            "username": user.username,
            "email": user.email,
            "name": user.name,
            "date_of_birth": "",
            "is_active": True,
        },
        instance=user,
    )

    assert form.is_valid(), form.errors


def test_admin_edit_rejects_another_users_email():
    user = UserFactory(email="user@example.com")
    other = UserFactory(email="other@example.com")
    form = UserEditForm(
        data={
            "username": user.username,
            "email": other.email,
            "name": user.name,
            "date_of_birth": "",
            "is_active": True,
        },
        instance=user,
    )

    assert not form.is_valid()
    assert "email" in form.errors


def test_add_email_rejects_disposable_email():
    user = UserFactory(email="user@example.com")
    form = AddEmailForm(user=user, data={"email": "user@mailinator.com"})

    assert not form.is_valid()
    assert "email" in form.errors


def test_add_email_rejects_variant_of_another_user():
    user = UserFactory(email="user@example.com")
    UserFactory(email="other@gmail.com")
    form = AddEmailForm(user=user, data={"email": "oth.er@gmail.com"})

    assert not form.is_valid()
    assert "email" in form.errors


def test_model_full_clean_rejects_disposable_email():
    user = User(username="disposable", email="user@mailinator.com")

    with pytest.raises(ValidationError) as exc:
        user.full_clean(exclude={"staff_state"})

    assert "email" in exc.value.message_dict


def test_model_full_clean_rejects_variant_conflict():
    UserFactory(email="user@gmail.com")
    user = User(username="variant", email="us.er@gmail.com")

    with pytest.raises(ValidationError) as exc:
        user.full_clean(exclude={"staff_state"})

    assert "email" in exc.value.message_dict


def test_blank_email_is_allowed():
    user = User(username="blank-email", email="")

    user.full_clean(exclude={"staff_state", "password"})
