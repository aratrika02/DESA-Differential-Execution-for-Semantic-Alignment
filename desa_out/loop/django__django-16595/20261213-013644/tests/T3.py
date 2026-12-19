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
from django.db.migrations.state import ProjectState

def optimize(label, keep_default):
    state = ProjectState()
    migrations.CreateModel("Book", [
        ("id", models.AutoField(primary_key=True)),
        ("title", models.CharField(max_length=256, null=True)),
    ]).state_forwards("books", state)
    operations = [
        migrations.AlterField("book", "title", models.CharField(max_length=128, null=True, default="earlier"), preserve_default=not keep_default),
        migrations.AlterField("book", "title", models.CharField(max_length=64, default="later"), preserve_default=keep_default),
    ]
    result = MigrationOptimizer().optimize(operations, "books")
    if not keep_default:
        last = result[-1]
        observe("temporary_migration_default", [last.preserve_default, last.field.default if last.field.has_default() else None])
    for operation in result:
        operation.state_forwards("books", state)
    field = state.apps.get_model("books", "Book")._meta.get_field("title")
    observe(label + "_state_default", [field.has_default(), field.default if field.has_default() else None])
    return len(result)

case("permanent_count", lambda: optimize("permanent", True))
case("temporary_count", lambda: optimize("temporary", False))
