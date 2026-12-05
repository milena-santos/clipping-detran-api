from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("collection", "0012_searchresult_clipping_date")]

    operations = [
        migrations.RenameField(
            model_name="collectionjob",
            old_name="search_on",
            new_name="requested_date",
        ),
        migrations.RenameField(
            model_name="searchresult",
            old_name="clipping_date",
            new_name="search_result_date",
        ),
    ]
