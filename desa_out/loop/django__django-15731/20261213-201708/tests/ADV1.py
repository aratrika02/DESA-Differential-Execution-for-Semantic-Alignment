from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import models, connection


class Person(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "repro"


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Person)
    return True


case("setup", setup)
case("update_alters_data", lambda: bool(getattr(Person.objects.update, "alters_data", False)))
case("private_update_alters_data", lambda: bool(getattr(Person.objects._update, "alters_data", False)))
case("bulk_create_count", lambda: len(Person.objects.bulk_create([Person(name="a"), Person(name="b")])))
case("update_rows", lambda: Person.objects.update(name="z"))
case("names_after_update", lambda: list(Person.objects.order_by("pk").values_list("name", flat=True)))
