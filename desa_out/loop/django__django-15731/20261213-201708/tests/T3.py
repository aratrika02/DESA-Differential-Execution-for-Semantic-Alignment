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


class Person(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = "repro"


case("abulk_create_signature", lambda: str(inspect.signature(Person.objects.abulk_create)))
