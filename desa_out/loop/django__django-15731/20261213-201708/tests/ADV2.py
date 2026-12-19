from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import models, connection
from django.template import Context, Engine


class Person(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "repro"


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(Person)
    Person.objects.create(name="a")
    Person.objects.create(name="b")
    return True


def private_update():
    field = Person._meta.get_field("name")
    Person.objects._update([(field, None, "q")])
    return list(Person.objects.order_by("pk").values_list("name", flat=True))


def render_update():
    t = Engine(string_if_invalid="INVALID").from_string("{{ m.update }}")
    return str(t.render(Context({"m": Person.objects})))


case("setup", setup)
case("aupdate_alters_data", lambda: bool(getattr(Person.objects.aupdate, "alters_data", False)))
case("names_after_private_update", private_update)
case("manager_has_delete", lambda: hasattr(Person.objects, "delete"))
case("manager_has_raw_delete", lambda: hasattr(Person.objects, "_raw_delete"))
case("raw_delete_rows", lambda: Person.objects.all()._raw_delete("default"))
case("count_after_delete", lambda: Person.objects.count())
case("template_update", render_update)
