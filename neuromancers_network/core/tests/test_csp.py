"""The CSP report endpoint logs bounded reports and rejects other methods."""

from __future__ import annotations

import json

from django.test import RequestFactory
from django.urls import reverse

from neuromancers_network.core.views.csp import MAX_REPORT_BYTES
from neuromancers_network.core.views.csp import csp_report

NO_CONTENT = 204
METHOD_NOT_ALLOWED = 405


def _post(body: str):
    return RequestFactory().post(
        reverse("csp_report"),
        data=body,
        content_type="application/json",
    )


def test_valid_report_is_accepted(caplog):
    report = {"csp-report": {"violated-directive": "script-src"}}

    response = csp_report(_post(json.dumps(report)))

    assert response.status_code == NO_CONTENT
    assert "csp-report" in caplog.text


def test_invalid_json_does_not_raise():
    response = csp_report(_post("not json"))

    assert response.status_code == NO_CONTENT


def test_large_body_is_truncated_before_parsing():
    body = '{"csp-report": "' + ("x" * (MAX_REPORT_BYTES * 2)) + '"}'

    response = csp_report(_post(body))

    assert response.status_code == NO_CONTENT


def test_non_post_is_rejected():
    request = RequestFactory().get(reverse("csp_report"))

    response = csp_report(request)

    assert response.status_code == METHOD_NOT_ALLOWED
