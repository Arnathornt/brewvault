from django.contrib.postgres.operations import CreateCollation
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("collection", "0004_pricesnapshot")]

    operations = [
        CreateCollation("natural_numbers", provider="icu", locale="und-u-kn-true"),
    ]
