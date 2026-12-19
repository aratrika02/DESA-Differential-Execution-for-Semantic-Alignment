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
        migrations.AlterField("Foo", "age", models.IntegerField()),
        migrations.RemoveField("Foo", "age"),
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return [[type(op).__name__, op.model_name.lower(), op.name] for op in result]

case("operations", lambda: optimize())
