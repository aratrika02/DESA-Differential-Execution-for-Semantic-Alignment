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
    def public_method(self, value, suffix='!'):
        return value + suffix


def as_manager_signature():
    class Person(models.Model):
        name = models.CharField(max_length=100)
        objects = CustomQuerySet.as_manager()

        class Meta:
            app_label = "repro"

    return str(inspect.signature(Person.objects.public_method))


case("as_manager_signature", lambda: as_manager_signature())
