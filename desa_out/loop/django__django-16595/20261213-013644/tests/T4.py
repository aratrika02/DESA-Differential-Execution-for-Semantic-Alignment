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
        migrations.AlterField("book", name, models.CharField(max_length=length, null=True))
        for name, length in [("title", 256), ("title", 128), ("author", 80), ("title", 64)]
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return sorted([type(op).__name__, op.model_name.lower(), op.name, op.field.max_length] for op in result)

case("alterations_by_target", lambda: optimize())
