from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import migrations, models
from django.db.migrations.optimizer import MigrationOptimizer

def check_added_title(apps, schema_editor):
    assert apps.get_model("books", "Book")._meta.get_field("title").max_length == 256

def optimize():
    operations = [
        migrations.AddField("book", "title", models.CharField(max_length=256, null=True)),
        migrations.RunPython(check_added_title),
        migrations.AlterField("book", "title", models.CharField(max_length=192, null=True)),
        migrations.AlterField("book", "title", models.CharField(max_length=128, null=True)),
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return [
        [type(op).__name__, op.elidable] if isinstance(op, migrations.RunPython)
        else [type(op).__name__, op.model_name.lower(), op.name, op.field.max_length]
        for op in result
    ]

case("operations", lambda: optimize())
