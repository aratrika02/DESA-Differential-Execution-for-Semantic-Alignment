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
        migrations.AddField("Foo", "age", models.IntegerField()),
        migrations.AlterField("Foo", "age", models.FloatField(default=2.4)),
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return [
        [type(op).__name__, op.model_name.lower(), op.name, type(op.field).__name__,
         op.field.default if op.field.has_default() else None]
        for op in result
    ]

case("added_field", lambda: optimize())
