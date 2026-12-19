"""Reproduce: M2M field with a ``through`` model living in another app.

Three apps: ``variavel``, ``fonte_variavel`` and ``fonte``.  ``fonte.FonteModel``
has a ManyToManyField to ``variavel.VariavelModel`` whose ``through`` model is
``fonte_variavel.FonteVariavelModel``.  Migrating the resulting migrations
fails with ``AttributeError: 'str' object has no attribute '_meta'``.
"""

import os
import sys
import tempfile

tmpdir = tempfile.mkdtemp(prefix="m2m_through_repro_")

APPS = {
    "variavel": """
from django.db.models import Model, TextField


class VariavelModel(Model):
    nome = TextField(unique=True)
    descricao = TextField()

    class Meta:
        db_table = "variaveis"
""",
    "fonte_variavel": """
from django.db.models import CASCADE, ForeignKey, Model


class FonteVariavelModel(Model):
    variavel = ForeignKey("variavel.VariavelModel", on_delete=CASCADE)
    fonte = ForeignKey("fonte.FonteModel", on_delete=CASCADE)

    class Meta:
        db_table = "fontes_variaveis"
""",
    "fonte": """
from django.db.models import DateField, ManyToManyField, Model, TextField


class FonteModel(Model):
    nome = TextField(unique=True)
    descricao = TextField()
    data_inicial = DateField()
    data_final = DateField(blank=True, null=True)
    variaveis = ManyToManyField(
        "variavel.VariavelModel",
        through="fonte_variavel.FonteVariavelModel",
    )

    class Meta:
        db_table = "fontes"
""",
}

for app_label, models_src in APPS.items():
    app_dir = os.path.join(tmpdir, app_label)
    os.makedirs(app_dir)
    with open(os.path.join(app_dir, "__init__.py"), "w"):
        pass
    with open(os.path.join(app_dir, "models.py"), "w") as fh:
        fh.write(models_src)

sys.path.insert(0, tmpdir)

import django  # noqa: E402
from django.conf import settings  # noqa: E402

settings.configure(
    INSTALLED_APPS=[
        "django.contrib.contenttypes",
        "django.contrib.auth",
        "variavel",
        "fonte_variavel",
        "fonte",
    ],
    DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
    },
    DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
    USE_TZ=True,
)
django.setup()

from django.core.management import call_command  # noqa: E402

call_command("makemigrations", "variavel", "fonte_variavel", "fonte", verbosity=0)

fonte_migration = os.path.join(tmpdir, "fonte", "migrations", "0001_initial.py")
print("--- generated fonte migration ---")
with open(fonte_migration) as fh:
    print(fh.read())
print("--- end of generated fonte migration ---")

try:
    call_command("migrate", verbosity=0)
except AttributeError as exc:
    print("AttributeError raised while migrating: %s" % exc)
    if "'str' object has no attribute '_meta'" in str(exc):
        print("BUG_REPRODUCED")
    else:
        raise
else:
    print("migrate completed without error")
    print("BUG_NOT_REPRODUCED")
