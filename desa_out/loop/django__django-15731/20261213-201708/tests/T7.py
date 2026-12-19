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
    def public_method(self):
        return "public"

    def _private_method(self):
        return "private"

    def _opted_in(self):
        return "opted in"
    _opted_in.queryset_only = False

    def opted_out(self):
        return "opted out"
    opted_out.queryset_only = True


class Person(models.Model):
    name = models.CharField(max_length=100)
    objects = models.Manager.from_queryset(CustomQuerySet)()

    class Meta:
        app_label = "repro"


case("public_call", lambda: Person.objects.public_method())
case("private_lookup", lambda: getattr(Person.objects, "_private_method"))
case("opted_in_call", lambda: Person.objects._opted_in())
case("opted_out_lookup", lambda: getattr(Person.objects, "opted_out"))
