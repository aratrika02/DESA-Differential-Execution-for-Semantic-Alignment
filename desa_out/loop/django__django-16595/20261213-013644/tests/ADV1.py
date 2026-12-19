from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import migrations, models


def describe(r):
    if isinstance(r, list):
        return [[type(op).__name__, op.model_name.lower(), op.name.lower(), op.field.max_length, op.preserve_default] for op in r]
    return r


def same_field():
    a1 = migrations.AlterField("book", "title", models.CharField(max_length=128, default="earlier"))
    a2 = migrations.AlterField("book", "title", models.CharField(max_length=64, default="later"), preserve_default=False)
    return describe(a1.reduce(a2, "books"))


def same_field_case_differs():
    a1 = migrations.AlterField("Book", "Title", models.CharField(max_length=128))
    a2 = migrations.AlterField("book", "title", models.CharField(max_length=64))
    return describe(a1.reduce(a2, "books"))


def other_field():
    a1 = migrations.AlterField("book", "title", models.CharField(max_length=128))
    a2 = migrations.AlterField("book", "author", models.CharField(max_length=64))
    return describe(a1.reduce(a2, "books"))


def other_model():
    a1 = migrations.AlterField("book", "title", models.CharField(max_length=128))
    a2 = migrations.AlterField("magazine", "title", models.CharField(max_length=64))
    return describe(a1.reduce(a2, "books"))


case("same_field", same_field)
case("same_field_case_differs", same_field_case_differs)
case("other_field", other_field)
case("other_model", other_model)
