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
    fields = [
        models.CharField(max_length=128, null=True),
        models.CharField(max_length=128, null=True, help_text="help"),
        models.CharField(max_length=128, null=True, help_text="help", default=None),
    ]
    operations = [migrations.AlterField("book", "title", field) for field in fields]
    result = MigrationOptimizer().optimize(operations, "books")
    return [
        [type(op).__name__, op.model_name.lower(), op.name, type(op.field).__name__,
         op.field.max_length, op.field.null, op.field.help_text, op.field.has_default(),
         op.field.default if op.field.has_default() else None]
        for op in result
    ]

case("alterations", lambda: optimize())
