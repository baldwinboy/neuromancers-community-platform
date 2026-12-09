from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ModerationConfig(AppConfig):
    name = "neuromancers_network.moderation"
    verbose_name = _("Moderation")

    def ready(self):
        from django.db.models.signals import post_delete  # noqa: PLC0415
        from django.db.models.signals import post_save  # noqa: PLC0415

        from .middleware import bust_ban_enforcement_cache  # noqa: PLC0415
        from .models import BanSettings  # noqa: PLC0415

        post_save.connect(
            bust_ban_enforcement_cache,
            sender=BanSettings,
            dispatch_uid="moderation.signals.bust_ban_enforcement_cache",
        )
        post_delete.connect(
            bust_ban_enforcement_cache,
            sender=BanSettings,
            dispatch_uid="moderation.signals.bust_ban_enforcement_cache_delete",
        )
