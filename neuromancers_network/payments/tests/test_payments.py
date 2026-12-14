from types import SimpleNamespace
from unittest.mock import patch

import pytest
import stripe
from django.core.cache import cache
from django.test import RequestFactory
from djstripe.enums import SubscriptionStatus

from neuromancers_network.core.models import StripeSettings
from neuromancers_network.payments.services import StripeBalanceError
from neuromancers_network.payments.services import create_express_dashboard_link
from neuromancers_network.payments.services import create_subscription_checkout
from neuromancers_network.payments.services import disconnect_stripe_account
from neuromancers_network.payments.services import ensure_payment_profile
from neuromancers_network.payments.services import ensure_stripe_account
from neuromancers_network.peers.models import PeerRequirementsSettings
from neuromancers_network.users.tests.factories import AccountFactory
from neuromancers_network.users.tests.factories import CustomerFactory
from neuromancers_network.users.tests.factories import PaymentProfileFactory
from neuromancers_network.users.tests.factories import PeerSubscriptionFactory
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PUBLISHABLE_KEY = "pk_test_123"
SECRET_KEY = "sk_test_123"  # noqa: S105
EXISTING_ACCOUNT_ID = "acct_existing"
NEW_ACCOUNT_ID = "acct_new"


def configure_stripe():
    config = StripeSettings.load()
    config.publishable_key = PUBLISHABLE_KEY
    config.secret_key = SECRET_KEY
    config.save()
    return config


def make_payment_profile(
    *,
    subscription_status=SubscriptionStatus.active,
    kyc_completed=True,
):
    payment_profile = PaymentProfileFactory(kyc_completed=kyc_completed)
    if subscription_status is not None:
        PeerSubscriptionFactory(
            payment_profile=payment_profile,
            subscription__status=subscription_status,
        )
    return payment_profile


class TestSubscriptionCheckout:
    def test_second_checkout_is_refused_while_one_is_in_progress(self):
        configure_stripe()
        requirements = PeerRequirementsSettings.load()
        requirements.peer_plan_price_ids = ["price_plan"]
        requirements.save()
        profile = PaymentProfileFactory()
        request = RequestFactory().get("/subscribe/")
        session = SimpleNamespace(
            id="cs_subscription",
            url="https://checkout.example/subscription",
        )
        lock_key = f"subscription.checkout:{profile.pk}"
        cache.delete(lock_key)

        with (
            patch(
                "neuromancers_network.payments.services.stripe.checkout.Session.create",
                return_value=session,
            ) as create_session,
            patch(
                "neuromancers_network.payments.services."
                "StripeSession.sync_from_stripe_data",
            ),
        ):
            url = create_subscription_checkout(profile, request)

            with pytest.raises(ValueError, match="already in progress"):
                create_subscription_checkout(profile, request)

        cache.delete(lock_key)
        assert url == session.url
        assert create_session.call_args.kwargs["idempotency_key"].startswith(
            f"subscription-checkout:{profile.pk}:",
        )


class TestEnsureStripeAccount:
    def test_returns_existing_account(self):
        profile = PaymentProfileFactory(
            stripe_connect_account_id=AccountFactory(id=EXISTING_ACCOUNT_ID),
        )

        account = ensure_stripe_account(profile.user)

        assert account.id == EXISTING_ACCOUNT_ID

    def test_creates_account_and_persists(self):
        configure_stripe()
        profile = PaymentProfileFactory(stripe_connect_account_id=None)

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Account.create",
            ) as create_account,
            patch(
                "neuromancers_network.payments.services.StripeAccount.sync_from_stripe_data",
            ) as sync_account,
        ):
            create_account.return_value = {"id": NEW_ACCOUNT_ID}
            sync_account.return_value = AccountFactory(id=NEW_ACCOUNT_ID)
            account = ensure_stripe_account(profile.user)

        profile.refresh_from_db()
        assert account.id == NEW_ACCOUNT_ID
        assert profile.stripe_connect_account_id_id == NEW_ACCOUNT_ID
        assert (
            create_account.call_args.kwargs["idempotency_key"]
            == f"connect-account:{profile.user.pk}"
        )

    def test_uses_configured_connect_country(self):
        config = configure_stripe()
        config.connect_country = "IE"
        config.save()
        user = UserFactory()

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Customer.create",
            ) as create_customer,
            patch(
                "neuromancers_network.payments.services."
                "StripeCustomer.sync_from_stripe_data",
            ) as sync_customer,
            patch(
                "neuromancers_network.payments.services.stripe.Account.create",
            ) as create_account,
            patch(
                "neuromancers_network.payments.services."
                "StripeAccount.sync_from_stripe_data",
            ) as sync_account,
        ):
            create_customer.return_value = {"id": "cus_country"}
            sync_customer.return_value = CustomerFactory(id="cus_country")
            create_account.return_value = {"id": NEW_ACCOUNT_ID}
            sync_account.return_value = AccountFactory(id=NEW_ACCOUNT_ID)
            ensure_stripe_account(user)

        assert create_account.call_args.kwargs["country"] == "IE"

    def test_bootstraps_profile_for_new_user(self):
        configure_stripe()
        user = UserFactory()

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Customer.create",
            ) as create_customer,
            patch(
                "neuromancers_network.payments.services."
                "StripeCustomer.sync_from_stripe_data",
            ) as sync_customer,
            patch(
                "neuromancers_network.payments.services.stripe.Account.create",
            ) as create_account,
            patch(
                "neuromancers_network.payments.services.StripeAccount.sync_from_stripe_data",
            ) as sync_account,
        ):
            create_customer.return_value = {"id": "cus_boot"}
            sync_customer.return_value = CustomerFactory(id="cus_boot")
            create_account.return_value = {"id": NEW_ACCOUNT_ID}
            sync_account.return_value = AccountFactory(id=NEW_ACCOUNT_ID)
            account = ensure_stripe_account(user)

        user.refresh_from_db()
        assert account.id == NEW_ACCOUNT_ID
        assert user.payment_profile.stripe_customer_id_id == "cus_boot"


class TestEnsurePaymentProfile:
    def test_creates_profile_and_customer(self):
        configure_stripe()
        user = UserFactory()

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Customer.create",
            ) as create_customer,
            patch(
                "neuromancers_network.payments.services."
                "StripeCustomer.sync_from_stripe_data",
            ) as sync_customer,
        ):
            create_customer.return_value = {"id": "cus_new"}
            sync_customer.return_value = CustomerFactory(id="cus_new")
            profile = ensure_payment_profile(user)

        assert profile.user == user
        assert profile.stripe_customer_id_id == "cus_new"
        assert user.payment_profile == profile
        assert (
            create_customer.call_args.kwargs["idempotency_key"] == f"customer:{user.pk}"
        )

    def test_requires_stripe_configuration(self):
        user = UserFactory()
        config = StripeSettings.load()
        config.secret_key = ""
        config.save()

        with pytest.raises(ValueError, match="secret key"):
            ensure_payment_profile(user)


class TestStripeClientConfiguration:
    def test_default_http_client_has_bounded_timeout(self):
        from neuromancers_network.payments.apps import STRIPE_TIMEOUT_SECONDS  # noqa: PLC0415

        assert stripe.default_http_client is not None
        assert (
            stripe.default_http_client._timeout  # noqa: SLF001
            == STRIPE_TIMEOUT_SECONDS
        )


class TestExpressDashboardLink:
    def test_without_account_raises(self):
        configure_stripe()
        profile = PaymentProfileFactory(stripe_connect_account_id=None)

        with pytest.raises(ValueError, match="no connected Stripe account"):
            create_express_dashboard_link(profile)


def empty_balance():
    return SimpleNamespace(available=[], pending=[])


class TestDisconnectStripeAccount:
    def test_deletes_account_and_unlinks_profile(self):
        configure_stripe()
        profile = PaymentProfileFactory(
            stripe_connect_account_id=AccountFactory(id=EXISTING_ACCOUNT_ID),
            kyc_completed=True,
        )

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Balance.retrieve",
                return_value=empty_balance(),
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Account.delete",
            ),
        ):
            disconnect_stripe_account(profile)

        profile.refresh_from_db()
        assert profile.stripe_connect_account_id_id is None
        assert profile.kyc_completed is False

    def test_noop_without_account(self):
        profile = PaymentProfileFactory(stripe_connect_account_id=None)

        with patch(
            "neuromancers_network.payments.services.stripe.Account.delete",
        ) as delete_account:
            disconnect_stripe_account(profile)

        delete_account.assert_not_called()

    def test_cancels_active_subscription_before_deleting(self):
        configure_stripe()
        profile = make_payment_profile()
        profile.stripe_connect_account_id = AccountFactory(id=EXISTING_ACCOUNT_ID)
        profile.save(update_fields=["stripe_connect_account_id"])
        subscription_id = profile.peer_subscription.subscription_id

        remote = SimpleNamespace(status=SubscriptionStatus.active)
        with (
            patch(
                "neuromancers_network.payments.services.stripe.Balance.retrieve",
                return_value=empty_balance(),
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Subscription.retrieve",
                return_value=remote,
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Subscription.cancel",
            ) as cancel,
            patch(
                "neuromancers_network.payments.services.stripe.Account.delete",
            ) as delete_account,
        ):
            disconnect_stripe_account(profile)

        cancel.assert_called_once_with(subscription_id)
        delete_account.assert_called_once_with(EXISTING_ACCOUNT_ID)

    def test_skips_already_canceled_subscription(self):
        configure_stripe()
        profile = make_payment_profile(
            subscription_status=SubscriptionStatus.canceled,
        )
        profile.stripe_connect_account_id = AccountFactory(id=EXISTING_ACCOUNT_ID)
        profile.save(update_fields=["stripe_connect_account_id"])

        remote = SimpleNamespace(status=SubscriptionStatus.canceled)
        with (
            patch(
                "neuromancers_network.payments.services.stripe.Balance.retrieve",
                return_value=empty_balance(),
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Subscription.retrieve",
                return_value=remote,
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Subscription.cancel",
            ) as cancel,
            patch(
                "neuromancers_network.payments.services.stripe.Account.delete",
            ),
        ):
            disconnect_stripe_account(profile)

        cancel.assert_not_called()

    def test_blocks_disconnect_when_balance_is_positive(self):
        configure_stripe()
        profile = PaymentProfileFactory(
            stripe_connect_account_id=AccountFactory(id=EXISTING_ACCOUNT_ID),
        )
        balance = SimpleNamespace(
            available=[{"amount": 250, "currency": "gbp"}],
            pending=[],
        )

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Balance.retrieve",
                return_value=balance,
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Account.delete",
            ) as delete_account,
            pytest.raises(StripeBalanceError, match="funds"),
        ):
            disconnect_stripe_account(profile)

        delete_account.assert_not_called()
        profile.refresh_from_db()
        assert profile.stripe_connect_account_id_id == EXISTING_ACCOUNT_ID

    def test_unlinks_when_account_is_already_gone(self):
        configure_stripe()
        profile = PaymentProfileFactory(
            stripe_connect_account_id=AccountFactory(id=EXISTING_ACCOUNT_ID),
        )
        gone = stripe.InvalidRequestError(
            "No such account",
            None,
            code="resource_missing",
        )

        with (
            patch(
                "neuromancers_network.payments.services.stripe.Balance.retrieve",
                return_value=empty_balance(),
            ),
            patch(
                "neuromancers_network.payments.services.stripe.Account.delete",
                side_effect=gone,
            ),
        ):
            disconnect_stripe_account(profile)

        profile.refresh_from_db()
        assert profile.stripe_connect_account_id_id is None


def make_event(account_id: str, account_data: dict | None = None):
    payload = {"id": account_id}
    if account_data:
        payload.update(account_data)
    return SimpleNamespace(
        data={"object": payload},
        default_api_key="sk_test",
    )


class TestAccountUpdatedSignal:
    def test_marks_kyc_completed_when_account_is_fully_onboarded(self):
        account = AccountFactory(id="acct_123")
        payment_profile = PaymentProfileFactory(
            stripe_connect_account_id=account,
            kyc_completed=False,
        )
        event = make_event(
            "acct_123",
            {
                "charges_enabled": True,
                "payouts_enabled": True,
                "details_submitted": True,
                "requirements": {
                    "currently_due": [],
                    "eventually_due": [],
                    "past_due": [],
                },
            },
        )

        with patch(
            "neuromancers_network.payments.signals.StripeAccount.sync_from_stripe_data",
        ):
            from neuromancers_network.payments.signals import handle_account_updated  # noqa: PLC0415

            handle_account_updated(sender=None, event=event)

        payment_profile.refresh_from_db()
        assert payment_profile.kyc_completed is True

    def test_leaves_kyc_incomplete_when_requirements_remain(self):
        account = AccountFactory(id="acct_456")
        payment_profile = PaymentProfileFactory(
            stripe_connect_account_id=account,
            kyc_completed=False,
        )
        event = make_event(
            "acct_456",
            {
                "charges_enabled": False,
                "payouts_enabled": False,
                "details_submitted": False,
                "requirements": {
                    "currently_due": ["external_account"],
                    "eventually_due": [],
                    "past_due": [],
                },
            },
        )

        from neuromancers_network.payments.signals import handle_account_updated  # noqa: PLC0415

        with patch(
            "neuromancers_network.payments.signals.StripeAccount.sync_from_stripe_data",
        ):
            handle_account_updated(sender=None, event=event)

        payment_profile.refresh_from_db()
        assert payment_profile.kyc_completed is False

    def test_incomplete_when_only_requirements_remain(self):
        account = AccountFactory(id="acct_789")
        payment_profile = PaymentProfileFactory(
            stripe_connect_account_id=account,
            kyc_completed=True,
        )
        event = make_event(
            "acct_789",
            {
                "charges_enabled": True,
                "payouts_enabled": True,
                "details_submitted": True,
                "requirements": {
                    "currently_due": ["individual.verification.document"],
                    "eventually_due": [],
                    "past_due": [],
                },
            },
        )

        from neuromancers_network.payments.signals import handle_account_updated  # noqa: PLC0415

        with patch(
            "neuromancers_network.payments.signals.StripeAccount.sync_from_stripe_data",
        ):
            handle_account_updated(sender=None, event=event)

        payment_profile.refresh_from_db()
        assert payment_profile.kyc_completed is False
