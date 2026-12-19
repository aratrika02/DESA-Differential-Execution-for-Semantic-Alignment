from desa_obs import case, observe

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
django.setup()

from django.db import models


class CustomQuerySet(models.QuerySet):
    def summarize(self, value, *, scale=1):
        return [value * scale, self.model.__name__]


class RoutedQuerySet(CustomQuerySet):
    def summarize(self, value, *, scale=1):
        return super().summarize(value, scale=scale) + ["routed"]


class CustomManager(models.Manager.from_queryset(CustomQuerySet)):
    def get_queryset(self):
        return RoutedQuerySet(model=self.model)


class Person(models.Model):
    name = models.CharField(max_length=100)
    objects = CustomManager()

    class Meta:
        app_label = "repro"


case("forwarded_result", lambda: Person.objects.summarize(4, scale=3))
case("extra_positional_argument", lambda: Person.objects.summarize(4, 3))
