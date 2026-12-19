"""Reproduce: makemigrations generates a migration that uses `models.Model`
in the `bases` argument of CreateModel, without importing `models`, so the
generated migration raises NameError: name 'models' is not defined.
"""
import os
import sys
import tempfile

tmpdir = tempfile.mkdtemp(prefix="repro_migration_")
app_dir = os.path.join(tmpdir, "app")
os.makedirs(os.path.join(app_dir, "migrations"))

with open(os.path.join(app_dir, "__init__.py"), "w") as f:
    f.write("")

with open(os.path.join(app_dir, "models.py"), "w") as f:
    f.write(
        "from django.db import models\n"
        "\n"
        "\n"
        "class MyField(models.TextField):\n"
        "    pass\n"
        "\n"
        "\n"
        "class MyBaseModel(models.Model):\n"
        "    class Meta:\n"
        "        abstract = True\n"
        "\n"
        "\n"
        "class MyMixin:\n"
        "    pass\n"
        "\n"
        "\n"
        "class MyModel(MyMixin, MyBaseModel):\n"
        "    name = MyField(primary_key=True)\n"
    )

with open(os.path.join(app_dir, "migrations", "__init__.py"), "w") as f:
    f.write("")

sys.path.insert(0, tmpdir)

import django  # noqa: E402
from django.conf import settings  # noqa: E402

settings.configure(
    INSTALLED_APPS=["app"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    USE_TZ=True,
)
django.setup()

from django.core.management import call_command  # noqa: E402

call_command("makemigrations", "app", verbosity=0)

migration_path = os.path.join(app_dir, "migrations", "0001_initial.py")
with open(migration_path) as f:
    migration_source = f.read()

# Show only the deterministic, relevant part of the generated file (the
# header contains a generation timestamp).
print("Relevant lines of the generated migration:")
for line in migration_source.splitlines():
    if line.startswith(("import ", "from ")) or "bases=" in line:
        print(line)
print("")

name_error = None
try:
    with open(migration_path) as f:
        source = f.read()
    exec(compile(source, migration_path, "exec"), {"__name__": "app.migrations.0001_initial"})
except NameError as exc:
    name_error = exc

if name_error is not None:
    print("Loading the generated migration raised NameError: %s" % name_error)
    print("BUG_REPRODUCED")
else:
    print("Loading the generated migration did not raise a NameError.")
    print("BUG_NOT_REPRODUCED")
