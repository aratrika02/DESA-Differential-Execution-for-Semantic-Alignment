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


sig = inspect.signature(Person.objects.bulk_create)
print("inspect.signature(Person.objects.bulk_create) =", sig)
print("expected: (objs, batch_size=None, ignore_conflicts=False)")

if str(sig) == "(*args, **kwargs)":
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
