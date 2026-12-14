"""Bounded reporting endpoint for Content-Security-Policy violations."""

from __future__ import annotations

import json
import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

MAX_REPORT_BYTES = 4096


@csrf_exempt
@require_POST
def csp_report(request):
    """Log a bounded CSP report; never reflect the payload to the browser."""
    raw = request.read(MAX_REPORT_BYTES)
    try:
        payload = json.loads(raw or b"{}")
    except TypeError, ValueError:
        payload = {"invalid": True}
    logger.warning("CSP report: %s", payload)
    return HttpResponse(status=204)
