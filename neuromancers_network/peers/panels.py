"""Admin panels for peer applications."""

from __future__ import annotations

from wagtail.admin.panels import Panel

from neuromancers_network.peers.submissions import question_chain
from neuromancers_network.peers.submissions import submission_chain


class PeerApplicationAnswersPanel(Panel):
    """Read-only view of the application's full submission chain."""

    class BoundPanel(Panel.BoundPanel):
        template_name = "wagtailadmin/panels/peer_application_answers.html"

        def get_context_data(self, parent_context=None):
            context = super().get_context_data(parent_context)
            application = self.instance
            chain = []
            if application is not None and application.pk is not None:
                chain = submission_chain(application)
            context["submission_chain"] = chain
            context["questions"] = (
                question_chain(application)
                if application is not None and application.pk is not None
                else []
            )
            return context
