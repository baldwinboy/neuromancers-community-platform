"""Seed the base page tree, home page and default site root.

This ran inside ``0003_seed_chrome`` until daisIE replaced
``audience_denied_page`` with ``audience_denied_destination``. That migration
executes at schema position ``0002`` but seeds through the *runtime* models, so
any later field change made it select a column the schema did not yet have
(``column core_homepage.audience_denied_destination does not exist``).

Seeding therefore lives here, after the schema is current, and depends on the
migration that applies the current page fields.
"""

from django.db import migrations


def _ensure_child(parent, page_class, *, slug, title):
    existing = parent.get_children().filter(slug=slug).first()
    if existing is not None:
        return existing.specific
    page = page_class(title=title, slug=slug, live=True)
    parent.add_child(instance=page)
    page.save_revision().publish()
    return page


def _seed_pages():
    # Page tree operations (add_child, get_children, save_revision) are only
    # available on the concrete models, not on historical migration models.
    from wagtail.models import Page  # noqa: PLC0415
    from wagtail.models import Site  # noqa: PLC0415

    from neuromancers_network.core.models.pages import DashboardPage  # noqa: PLC0415
    from neuromancers_network.core.models.pages import HomePage  # noqa: PLC0415
    from neuromancers_network.core.models.pages import ProfileIndexPage  # noqa: PLC0415
    from neuromancers_network.core.models.pages import SearchPage  # noqa: PLC0415
    from neuromancers_network.core.models.pages import SettingsPage  # noqa: PLC0415

    root = Page.objects.filter(depth=1).first()
    if root is None:
        return

    home = HomePage.objects.first()
    if home is None:
        welcome = Page.objects.filter(depth=2, slug="home").first()
        if welcome is not None:
            welcome.slug = "welcome-page"
            welcome.live = False
            welcome.save(update_fields=["slug", "live"])
        home = HomePage(title="NEUROMANCERS Network", slug="home", live=True)
        root.add_child(instance=home)
        home.save_revision().publish()

    _ensure_child(home, SearchPage, slug="search", title="Search")
    _ensure_child(home, ProfileIndexPage, slug="u", title="Members")
    _ensure_child(home, DashboardPage, slug="dashboard", title="Dashboard")
    _ensure_child(home, SettingsPage, slug="settings", title="Settings")

    site = Site.objects.filter(is_default_site=True).first() or Site.objects.first()
    if site is not None and site.root_page_id != home.pk:
        site.root_page = home
        site.save(update_fields=["root_page"])


def forwards(apps, schema_editor):
    _seed_pages()


def backwards(apps, schema_editor):
    """No reverse: removing seeded pages would delete admin-authored content."""


class Migration(migrations.Migration):
    dependencies = [
        (
            "core",
            "0025_remove_bookingdetailtemplate_audience_denied_page_and_more",
        ),
        # Saving pages triggers the search backend, which needs its index table.
        ("wagtailsearch", "0010_add_text_fields"),
    ]
    operations = [
        migrations.RunPython(forwards, backwards),
    ]
