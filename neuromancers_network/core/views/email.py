"""Admin view to send a test email through the configured SMTP backend."""

from __future__ import annotations

import logging
from smtplib import SMTPException

from django.contrib import messages
from django.core.mail import send_mail
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView
from wagtail.admin.auth import require_admin_access

from neuromancers_network.core.forms import SendTestEmailForm
from neuromancers_network.core.mailer import EmailNotConfiguredError

logger = logging.getLogger(__name__)


@method_decorator(require_admin_access, name="dispatch")
class SendTestEmailView(FormView):
    """Send a test email to a recipient supplied by the admin."""

    template_name = "wagtailadmin/email/send_test.html"
    form_class = SendTestEmailForm

    def form_valid(self, form):
        try:
            sent = send_mail(
                subject=_("NEUROMANCERS test email"),
                message=_("This is a test email from the NEUROMANCERS admin."),
                from_email=None,
                recipient_list=[form.cleaned_data["email"]],
                fail_silently=False,
            )
        except EmailNotConfiguredError, OSError, SMTPException, ValueError:
            logger.exception("Test email could not be sent")
            messages.error(
                self.request,
                _(
                    "The test email could not be sent. Check the email "
                    "configuration and the server logs.",
                ),
            )
            return self.form_invalid(form)

        if not sent:
            messages.error(
                self.request,
                _(
                    "The test email was not accepted by the email backend. "
                    "Check the email configuration.",
                ),
            )
            return self.form_invalid(form)

        messages.success(self.request, _("Test email sent."))
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("wagtailadmin_home")
