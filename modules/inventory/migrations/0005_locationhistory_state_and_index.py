# Correct non-destructive migration for Inventory History.
# Generated to replace the accidental 0005_remove_invitem_category_and_more.py.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0004_invlocation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="locationhistory",
            options={"ordering": ["-created_at"]},
        ),
        migrations.AlterField(
            model_name="locationhistory",
            name="changed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="inv_location_changes",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddIndex(
            model_name="locationhistory",
            index=models.Index(
                fields=["item"],
                name="office_inve_item_id_7c1d23_idx",
            ),
        ),
    ]
