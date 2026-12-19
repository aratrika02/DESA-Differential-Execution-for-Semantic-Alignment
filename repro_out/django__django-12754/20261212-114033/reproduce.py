import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.core.exceptions import FieldError
from django.db import connection, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.migration import Migration
from django.db.migrations.state import ModelState, ProjectState


def make_state(model_states):
    state = ProjectState()
    for ms in model_states:
        state.add_model(ms.clone())
    return state


# Before: Readable has a "title" field.
readable_with_title = ModelState("testapp", "Readable", [
    ("id", models.AutoField(primary_key=True)),
    ("title", models.CharField(max_length=200)),
])

# After: Readable is empty and Book (a new subclass of Readable) has "title".
readable_empty = ModelState("testapp", "Readable", [
    ("id", models.AutoField(primary_key=True)),
])
book_with_title = ModelState("testapp", "Book", [
    ("readable_ptr", models.OneToOneField(
        "testapp.Readable", models.CASCADE, parent_link=True, primary_key=True)),
    ("title", models.CharField(max_length=200)),
], bases=("testapp.readable",))

before = make_state([readable_with_title])
after = make_state([readable_empty, book_with_title])

# makemigrations: the autodetector produces the operations.
changes = MigrationAutodetector(before, after)._detect_changes()
generated = changes["testapp"][0]
print("makemigrations generated operations:")
for op in generated.operations:
    print("   ", op.describe() if hasattr(op, "describe") else repr(op))

# Create the "before" table so the migration has something to run against.
with connection.schema_editor() as editor:
    for model in before.apps.get_models():
        editor.create_model(model)

# migrate: apply the generated migration, exactly as the executor does.
migration = Migration("0002_auto", "testapp")
migration.operations = generated.operations
try:
    with connection.schema_editor() as editor:
        migration.apply(before.clone(), editor)
except FieldError as e:
    print("FieldError:", e)
    print("BUG_REPRODUCED")
else:
    print("Migration applied without error.")
    print("BUG_NOT_REPRODUCED")
