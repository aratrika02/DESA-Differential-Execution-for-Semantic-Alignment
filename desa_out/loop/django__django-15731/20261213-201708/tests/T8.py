from desa_obs import case, observe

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


case("method_name", lambda: Person.objects.bulk_create.__name__)
case("docstring_matches", lambda: Person.objects.bulk_create.__doc__ == models.QuerySet.bulk_create.__doc__)
