import logging
from unittest.mock import patch

import pytest
from allauth.usersessions.models import UserSession
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore as DBSessionStore
from django.contrib.sessions.models import Session
from django.db import DatabaseError
from django.test import Client
from django.test import RequestFactory
from django.test import override_settings
from django.urls import reverse

from neuromancers_network.users.actions import account_logout
from neuromancers_network.users.actions import account_revoke_other_sessions
from neuromancers_network.users.actions import account_revoke_sessions
from neuromancers_network.users.sessions import active_session_keys
from neuromancers_network.users.sessions import end_other_sessions
from neuromancers_network.users.sessions import end_sessions_for_user
from neuromancers_network.users.signals import delete_user_session_on_logout
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _make_session(user) -> str:
    store = DBSessionStore()
    store[SESSION_KEY] = str(user.pk)
    store.create()
    return store.session_key


def _make_tracked_session(user) -> str:
    key = _make_session(user)
    UserSession.objects.create(
        user=user,
        session_key=key,
        ip="127.0.0.1",
        user_agent="pytest",
    )
    return key


def _request_for(user, session_key=None):
    request = RequestFactory().get("/")
    if session_key is not None:
        request.session = DBSessionStore(session_key)
    else:
        request.session = DBSessionStore()
    request.user = user
    return request


class TestEndSessionsForUser:
    def test_ends_tracked_and_untracked(self):
        user = UserFactory()
        other_user = UserFactory()

        tracked = _make_tracked_session(user)
        untracked = _make_session(user)
        foreign = _make_tracked_session(other_user)

        ended = end_sessions_for_user(user)

        expected_ended = 2
        assert ended == expected_ended
        assert not UserSession.objects.filter(user=user).exists()
        assert not Session.objects.filter(
            session_key__in=[tracked, untracked],
        ).exists()
        assert UserSession.objects.filter(user=other_user).exists()
        assert Session.objects.filter(session_key=foreign).exists()

    def test_logs_corrupt_row(self, caplog):
        user = UserFactory()
        valid = _make_session(user)
        corrupt_key = "corrupt-key-2"
        Session.objects.create(
            session_key=corrupt_key,
            session_data="garbage",
            expire_date=Session.objects.get(session_key=valid).expire_date,
        )

        with caplog.at_level(
            logging.WARNING,
            logger="django.security.SuspiciousSession",
        ):
            ended = end_sessions_for_user(user)

        assert ended == 1
        assert not Session.objects.filter(session_key=valid).exists()
        assert Session.objects.filter(session_key=corrupt_key).exists()
        assert "Session data corrupted" in caplog.text

    def test_logs_out_current_request(self):
        user = UserFactory()
        current = _make_tracked_session(user)
        _make_session(user)

        request = _request_for(user, current)
        ended = end_sessions_for_user(user, request=request)

        expected_ended = 2
        assert ended == expected_ended
        assert not UserSession.objects.filter(user=user).exists()
        assert not request.user.is_authenticated
        assert getattr(request.session, "session_key", None) is None

    def test_leaves_other_users_request_signed_in(self):
        user = UserFactory()
        actor = UserFactory()
        _make_session(user)

        actor_session = _make_session(actor)
        request = _request_for(actor, actor_session)

        ended = end_sessions_for_user(user, request=request)

        assert ended == 1
        assert request.user.is_authenticated
        assert request.user.pk == actor.pk
        assert Session.objects.filter(session_key=actor_session).exists()

    def test_is_idempotent(self):
        user = UserFactory()
        _make_session(user)

        first = end_sessions_for_user(user)
        second = end_sessions_for_user(user)

        assert first == 1
        assert second == 0

    def test_non_db_engine_skips_untracked(self, monkeypatch, caplog):
        user = UserFactory()
        key = _make_session(user)

        monkeypatch.setattr(
            "neuromancers_network.users.sessions.settings.SESSION_ENGINE",
            "django.contrib.sessions.backends.cache",
        )

        with caplog.at_level(
            logging.WARNING,
            logger="neuromancers_network.users.sessions",
        ):
            ended = end_sessions_for_user(user)

        assert ended == 0
        assert Session.objects.filter(session_key=key).exists()
        assert "not DB-backed" in caplog.text

    def test_anonymous_user_returns_zero(self):
        assert end_sessions_for_user(AnonymousUser()) == 0


class TestEndOtherSessions:
    def test_preserves_current_tracked(self):
        user = UserFactory()
        current = _make_tracked_session(user)
        other = _make_tracked_session(user)

        request = _request_for(user, current)
        ended = end_other_sessions(request, user)

        assert ended == 1
        assert UserSession.objects.filter(session_key=current).exists()
        assert Session.objects.filter(session_key=current).exists()
        assert not UserSession.objects.filter(session_key=other).exists()
        assert not Session.objects.filter(session_key=other).exists()
        assert request.user.is_authenticated

    def test_preserves_current_untracked(self):
        user = UserFactory()
        current = _make_session(user)
        other = _make_tracked_session(user)

        request = _request_for(user, current)
        ended = end_other_sessions(request, user)

        assert ended == 1
        assert Session.objects.filter(session_key=current).exists()
        assert not Session.objects.filter(session_key=other).exists()

    def test_excludes_current_from_untracked_scan(self):
        user = UserFactory()
        current = _make_session(user)
        other = _make_session(user)

        request = _request_for(user, current)
        ended = end_other_sessions(request, user)

        assert ended == 1
        assert Session.objects.filter(session_key=current).exists()
        assert not Session.objects.filter(session_key=other).exists()


class TestActiveSessionKeys:
    def test_lists_only_owned_sessions(self):
        user = UserFactory()
        mine = _make_session(user)
        _make_session(UserFactory())

        assert active_session_keys(user) == [mine]

    def test_streams_beyond_batch_size(self, monkeypatch):
        user = UserFactory()
        keys = [_make_session(user) for _ in range(5)]
        monkeypatch.setattr(
            "neuromancers_network.users.sessions._SESSION_SCAN_BATCH_SIZE",
            2,
        )

        result = active_session_keys(user)

        assert sorted(result) == sorted(keys)
        expected_count = 5
        assert len(result) == expected_count


class TestRevokeAllSessionsView:
    def test_url(self):
        assert reverse("usersessions_revoke_all") == "/account/sessions/revoke-all/"

    def test_get_returns_405(self):
        user = UserFactory()
        client = Client()
        client.force_login(user)
        response = client.get(reverse("usersessions_revoke_all"))
        expected_status_code = 405
        assert response.status_code == expected_status_code

    def test_anonymous_post_redirects_to_login(self):
        response = Client().post(reverse("usersessions_revoke_all"))
        expected_status_code = 302
        assert response.status_code == expected_status_code
        assert response["Location"].startswith("/login/")

    def test_csrf_enforced(self):
        user = UserFactory()
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        response = client.post(reverse("usersessions_revoke_all"))
        expected_status_code = 403
        assert response.status_code == expected_status_code

    def test_post_revokes_all_and_redirects_home(self):
        user = UserFactory()
        other = UserFactory()
        other_key = _make_tracked_session(other)
        tracked_key = _make_tracked_session(user)
        untracked_key = _make_session(user)

        client = Client()
        client.force_login(user)
        response = client.post(reverse("usersessions_revoke_all"))

        expected_status_code = 302
        assert response.status_code == expected_status_code
        assert response["Location"] == "/"
        assert not UserSession.objects.filter(user=user).exists()
        assert not Session.objects.filter(
            session_key__in=[tracked_key, untracked_key],
        ).exists()
        assert UserSession.objects.filter(session_key=other_key).exists()

    def test_double_post_is_safe(self):
        user = UserFactory()
        client = Client()
        client.force_login(user)

        first = client.post(reverse("usersessions_revoke_all"))
        second = client.post(reverse("usersessions_revoke_all"))

        expected_status_code = 302
        assert first.status_code == expected_status_code
        assert first["Location"] == "/"
        expected_status_code = 302
        assert second.status_code == expected_status_code
        assert "/login/" in second["Location"]


class TestSessionActions:
    def test_account_revoke_sessions_redirects_home(self):
        user = UserFactory()
        _make_tracked_session(user)

        request = _request_for(user, _make_tracked_session(user))
        response = account_revoke_sessions(request, {})

        expected_status_code = 302
        assert response.status_code == expected_status_code
        assert response["Location"] == "/"
        assert not UserSession.objects.filter(user=user).exists()

    def test_account_revoke_other_sessions_redirects_back(self):
        user = UserFactory()
        current = _make_tracked_session(user)
        other = _make_session(user)

        request = _request_for(user, current)
        request.META["HTTP_REFERER"] = "/dashboard/"
        response = account_revoke_other_sessions(request, {})

        expected_status_code = 302
        assert response.status_code == expected_status_code
        assert response["Location"] == "/dashboard/"
        assert UserSession.objects.filter(session_key=current).exists()
        assert Session.objects.filter(session_key=current).exists()
        assert not Session.objects.filter(session_key=other).exists()

    def test_account_logout_uses_allauth_flow(self):
        user = UserFactory()
        key = _make_tracked_session(user)

        request = _request_for(user, key)
        response = account_logout(request, {})

        expected_status_code = 302
        assert response.status_code == expected_status_code
        assert response["Location"] == "/"
        assert not request.user.is_authenticated
        assert not UserSession.objects.filter(session_key=key).exists()


class TestLogoutSignal:
    def test_no_session_key_is_noop(self):
        request = RequestFactory().get("/")
        delete_user_session_on_logout(
            sender=UserFactory().__class__,
            request=request,
            user=None,
        )

    def test_logs_database_errors(self, caplog):
        user = UserFactory()
        key = _make_tracked_session(user)
        request = _request_for(user, key)

        with (
            patch.object(
                UserSession.objects,
                "filter",
                side_effect=DatabaseError("boom"),
            ),
            caplog.at_level(
                logging.ERROR,
                logger="neuromancers_network.users.signals",
            ),
        ):
            delete_user_session_on_logout(
                sender=user.__class__,
                request=request,
                user=user,
            )

        assert "Failed to delete UserSession" in caplog.text


class TestSessionEngineSettings:
    def test_engine_and_cache_alias(self, settings):
        assert settings.SESSION_ENGINE == ("django.contrib.sessions.backends.cached_db")
        assert settings.SESSION_CACHE_ALIAS == "default"

    def test_session_round_trips_through_configured_engine(self, settings, user):
        from importlib import import_module  # noqa: PLC0415

        engine = import_module(settings.SESSION_ENGINE)
        store = engine.SessionStore()
        store[SESSION_KEY] = str(user.pk)
        store.create()

        loaded = engine.SessionStore(store.session_key)
        assert loaded.get(SESSION_KEY) == str(user.pk)

    def test_session_survives_cache_miss(self, user):
        with override_settings(
            CACHES={
                "default": {
                    "BACKEND": "django.core.cache.backends.dummy.DummyCache",
                },
            },
        ):
            from importlib import import_module  # noqa: PLC0415

            from django.conf import settings as django_settings  # noqa: PLC0415

            engine = import_module(django_settings.SESSION_ENGINE)
            store = engine.SessionStore()
            store[SESSION_KEY] = str(user.pk)
            store.create()

            loaded = engine.SessionStore(store.session_key)
            assert loaded.get(SESSION_KEY) == str(user.pk)
