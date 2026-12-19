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

def optimize():
    operations = [
        migrations.AlterField("Foo", "name", models.CharField(max_length=255)),
        migrations.RenameField("Foo", "name", "title"),
        migrations.RenameField("Foo", "title", "nom"),
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return [
        [type(op).__name__, op.model_name.lower(), op.old_name, op.new_name]
        if isinstance(op, migrations.RenameField)
        else [type(op).__name__, op.model_name.lower(), op.name, op.field.max_length]
        for op in result
    ]

case("operations", lambda: optimize())
