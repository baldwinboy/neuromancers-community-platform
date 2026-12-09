"""Apply the project email validator policy to ``User.email``.

This changes field validators only; no database column or data changes.
"""

from django.db import migrations
from django.db import models

import neuromancers_network.users.email_validators


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0003_delete_profile_edit_form_page"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="email",
            field=models.EmailField(
                blank=True,
                max_length=254,
                validators=[
                    neuromancers_network.users.email_validators.validate_user_email,
                ],
                verbose_name="email address",
            ),
        ),
    ]
