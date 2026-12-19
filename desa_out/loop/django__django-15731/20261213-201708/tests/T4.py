from desa_obs import case, observe
import inspect

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import models


class CustomQuerySet(models.QuerySet):
    def public_method(self, value: int, /, offset=0, *, scale=1) -> int:
        return (value + offset) * scale


def custom_signature():
    class Person(models.Model):
        name = models.CharField(max_length=100)
        objects = models.Manager.from_queryset(CustomQuerySet)()

        class Meta:
            app_label = "repro"

    return str(inspect.signature(Person.objects.public_method))


case("custom_signature", lambda: custom_signature())
