from django.conf import settings
from django.conf.urls.static import static
from django.urls import include
from django.urls import path
from django.views.generic import RedirectView
from wagtail import urls as wagtail_urls
from wagtail.admin import urls as wagtailadmin_urls
from wagtail.documents import urls as wagtaildocs_urls

from neuromancers_network.core.views.calendar import AppleCalendarConnectView
from neuromancers_network.core.views.calendar import BookingCalendarDownloadView
from neuromancers_network.core.views.calendar import CalendarConflictDismissView
from neuromancers_network.core.views.calendar import CalendarDisconnectView
from neuromancers_network.core.views.calendar import CalendarFeedView
from neuromancers_network.core.views.calendar import CalendarManagementView
from neuromancers_network.core.views.calendar import CalendarSyncNowView
from neuromancers_network.core.views.calendar import CalendarTokenActionView
from neuromancers_network.core.views.calendar import OAuthCallbackView
from neuromancers_network.core.views.calendar import OAuthConnectView
from neuromancers_network.core.views.consent import accept_consent
from neuromancers_network.core.views.consent import reset_consent
from neuromancers_network.core.views.newsletter import unsubscribe
from neuromancers_network.core.views.provider_webhooks import daily_webhook
from neuromancers_network.core.views.provider_webhooks import whereby_webhook
from neuromancers_network.meetings.views import PaymentCancelledView
from neuromancers_network.meetings.views import PaymentSuccessView
from neuromancers_network.moderation.views import AccountDeletionCancelView
from neuromancers_network.moderation.views import DataExportDownloadView
from neuromancers_network.moderation.views import SupportTicketDetailView
from neuromancers_network.moderation.views import SupportTicketListView
from neuromancers_network.users.views import RevokeAllSessionsView

from .api import api

urlpatterns = [
    # DJ Stripe — includes webhook endpoint at /stripe/webhook/<uuid>/
    path("stripe/", include("djstripe.urls", namespace="djstripe")),
    # Wagtail
    path("cms/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
    # API base url
    path("api/", api.urls),
    # Provider meeting webhooks (signature-verified)
    path("webhooks/whereby/", whereby_webhook, name="whereby_webhook"),
    path("consent/accept/", accept_consent, name="consent_accept"),
    path("consent/reset/", reset_consent, name="consent_reset"),
    path("webhooks/daily/", daily_webhook, name="daily_webhook"),
    # Signed account-deletion cancellation link
    path(
        "account/deletion/cancel/<str:token>/",
        AccountDeletionCancelView.as_view(),
        name="account_deletion_cancel",
    ),
    # Private data-export download (signed, owner/staff only)
    path(
        "exports/<int:pk>/<str:token>/",
        DataExportDownloadView.as_view(),
        name="data_export_download",
    ),
    # Wagtail DaisIE
    path("daisie/", include("wagtail_daisIE.dynamic.urls")),
    # DaisIE Tailwind artifacts and compilation input
    path("daisie/tailwind/", include("wagtail_daisIE.tailwindcss.urls")),
    # Newsletter unsubscribe (signed, no login required)
    path(
        "newsletter/unsubscribe/<str:token>/",
        unsubscribe,
        name="newsletter_unsubscribe",
    ),
    # DaisIE notifications (newsletter subscribe/unsubscribe)
    path("", include("wagtail_daisIE.notifications.urls")),
    # Calendar feed, downloads and management.
    path(
        "calendar/bookings/<int:pk>.ics",
        BookingCalendarDownloadView.as_view(),
        name="calendar_booking_download",
    ),
    path(
        "calendar/connect/google/",
        OAuthConnectView.as_view(),
        {"provider": "google"},
        name="calendar_connect_google",
    ),
    path(
        "calendar/connect/google/callback/",
        OAuthCallbackView.as_view(),
        {"provider": "google"},
        name="calendar_connect_google_callback",
    ),
    path(
        "calendar/connect/microsoft/",
        OAuthConnectView.as_view(),
        {"provider": "microsoft"},
        name="calendar_connect_microsoft",
    ),
    path(
        "calendar/connect/microsoft/callback/",
        OAuthCallbackView.as_view(),
        {"provider": "microsoft"},
        name="calendar_connect_microsoft_callback",
    ),
    path(
        "calendar/connect/apple/",
        AppleCalendarConnectView.as_view(),
        name="calendar_connect_apple",
    ),
    path(
        "calendar/disconnect/<str:provider>/",
        CalendarDisconnectView.as_view(),
        name="calendar_disconnect",
    ),
    path(
        "calendar/connections/<int:pk>/sync/",
        CalendarSyncNowView.as_view(),
        name="calendar_connection_sync",
    ),
    path(
        "calendar/conflicts/<int:pk>/dismiss/",
        CalendarConflictDismissView.as_view(),
        name="calendar_conflict_dismiss",
    ),
    path(
        "calendar/<uuid:token>.ics",
        CalendarFeedView.as_view(),
        name="calendar_feed",
    ),
    path(
        "dashboard/calendar/",
        CalendarManagementView.as_view(),
        name="calendar_management",
    ),
    path(
        "dashboard/calendar/rotate/",
        CalendarTokenActionView.as_view(),
        {"action": "rotate"},
        name="calendar_token_rotate",
    ),
    path(
        "dashboard/calendar/revoke/",
        CalendarTokenActionView.as_view(),
        {"action": "revoke"},
        name="calendar_token_revoke",
    ),
    # Stripe Checkout return pages
    path(
        "pay/success/",
        PaymentSuccessView.as_view(),
        name="payment_success",
    ),
    path(
        "pay/cancelled/",
        PaymentCancelledView.as_view(),
        name="payment_cancelled",
    ),
    # App-owned Dashboard section forms
    path("dashboard/forms/", include("neuromancers_network.users.settings")),
    path(
        "settings/",
        RedirectView.as_view(url="/dashboard/", permanent=True),
        name="settings_redirect",
    ),
    path(
        "signup/",
        RedirectView.as_view(pattern_name="account_signup", permanent=False),
        name="signup_shortcut",
    ),
    # htmx fragments for meeting form pages (duration-tier repeater)
    path("meetings/", include("neuromancers_network.meetings.urls")),
    # Media
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
    # Allauth
    path(
        "account/sessions/revoke-all/",
        RevokeAllSessionsView.as_view(),
        name="usersessions_revoke_all",
    ),
    path("account/sessions", include("allauth.usersessions.urls")),
    path("", include("allauth.account.urls")),
    # Member support tickets
    path("support/", SupportTicketListView.as_view(), name="support_ticket_list"),
    path(
        "support/<int:pk>/",
        SupportTicketDetailView.as_view(),
        name="support_ticket_detail",
    ),
    path("", include(wagtail_urls)),
]

if getattr(settings, "DEBUG", False):
    try:
        import debug_toolbar

        urlpatterns += [path("__debug__/", include(debug_toolbar.urls))]
    except ImportError:
        pass

# Admin-designed error pages.
handler400 = "wagtail_daisIE.errors.handlers.handler400"
handler401 = "wagtail_daisIE.errors.handlers.handler401"
handler403 = "wagtail_daisIE.errors.handlers.handler403"
handler404 = "wagtail_daisIE.errors.handlers.handler404"
handler429 = "wagtail_daisIE.errors.handlers.handler429"
handler500 = "wagtail_daisIE.errors.handlers.handler500"
