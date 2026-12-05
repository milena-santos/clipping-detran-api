from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("collection", "0011_searchresult_google_date")]

    operations = [
        migrations.RenameField(
            model_name="searchresult",
            old_name="google_date",
            new_name="clipping_date",
        ),
    ]
