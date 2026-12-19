from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import models
from django.template import Context, Engine


class CustomQuerySet(models.QuerySet):
    def needs_value(self, value):
        return value


def render():
    class Person(models.Model):
        name = models.CharField(max_length=100)
        objects = CustomQuerySet.as_manager()

        class Meta:
            app_label = "repro"

    template = Engine(string_if_invalid="INVALID").from_string("{{ manager.needs_value }}")
    return str(template.render(Context({"manager": Person.objects})))


case("rendered_value", lambda: render())
