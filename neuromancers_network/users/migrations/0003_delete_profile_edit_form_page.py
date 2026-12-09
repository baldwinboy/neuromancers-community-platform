"""Remove the admin-authored Profile Edit page.

Page content, revisions and form submissions are deleted irreversibly. The
reverse migration recreates empty tables but cannot restore page data.
"""

from django.db import migrations
from django.db.models import Q
from django.db.models.functions import Length


def delete_profile_pages(apps, schema_editor):
    """Delete ProfileEditFormPage page rows and repair the page tree."""
    Page = apps.get_model("wagtailcore", "Page")
    ContentType = apps.get_model("contenttypes", "ContentType")
    profile_page_model = apps.get_model("users", "ProfileEditFormPage")

    page_ids = list(profile_page_model.objects.values_list("page_ptr_id", flat=True))
    if page_ids:
        targets = list(
            Page.objects.filter(pk__in=page_ids).only("pk", "path", "depth"),
        )
        if targets:
            steplen = len(targets[0].path) // targets[0].depth
            query = Q()
            for target in targets:
                query |= Q(path__startswith=target.path)

            parent_paths = {
                target.path[:-steplen] for target in targets if target.depth > 1
            }

            Page.objects.filter(query).delete()

            # Historical Page models use a plain QuerySet rather than
            # MP_NodeQuerySet, so recompute numchild explicitly.
            for parent_path in parent_paths:
                child_count = (
                    Page.objects.annotate(path_len=Length("path"))
                    .filter(
                        path__startswith=parent_path,
                        path_len=len(parent_path) + steplen,
                    )
                    .count()
                )
                Page.objects.filter(path=parent_path).update(
                    numchild=child_count,
                )

    ContentType.objects.filter(
        app_label="users",
        model__in=["profileeditformpage", "profileeditformfield"],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0002_profileeditformpage_profileeditformfield"),
    ]

    operations = [
        migrations.RunPython(
            delete_profile_pages,
            migrations.RunPython.noop,
        ),
        # The page-specific fields are removed together with the models; this
        # avoids PostgreSQL refusing to drop page_ptr while the form-field table
        # still references it.
        migrations.DeleteModel(name="ProfileEditFormField"),
        migrations.DeleteModel(name="ProfileEditFormPage"),
    ]
