from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from wagtail.admin.forms.models import WagtailAdminModelForm

from neuromancers_network.peers.models import PeerProfile
from neuromancers_network.taxonomy.forms import AllowedTagsCountriesFormMixin


class PeerProfileAdminForm(AllowedTagsCountriesFormMixin, WagtailAdminModelForm):
    """Admin form enforcing that peer tags/countries are allowed.

    Peer and Verified status are audited transitions, so they are granted from
    the Peer list actions rather than by editing this form.
    """

    def clean(self):
        cleaned_data = super().clean()
        if "is_approved" not in cleaned_data or not self.instance.pk:
            return cleaned_data

        current = (
            PeerProfile.objects.filter(pk=self.instance.pk)
            .values_list("is_approved", flat=True)
            .first()
        )
        if current is not None and bool(cleaned_data["is_approved"]) != current:
            raise ValidationError(
                {
                    "is_approved": _(
                        "Peer status is changed from the Peer list so the change is "
                        "audited. Use the Grant or Revoke Peer status actions there.",
                    ),
                },
            )
        return cleaned_data
