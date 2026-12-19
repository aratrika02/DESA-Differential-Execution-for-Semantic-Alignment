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
        migrations.AlterField(model, name, models.CharField(max_length=length))
        for model, name, length in [("book", "author", 80), ("book", "title", 128), ("magazine", "title", 64)]
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    return sorted([type(op).__name__, op.model_name.lower(), op.name, op.field.max_length] for op in result)

case("alterations_by_target", lambda: optimize())
