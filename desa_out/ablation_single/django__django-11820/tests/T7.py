from desa_obs import case, observe
import os
import sys
import types

import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=[],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

test_app = types.ModuleType('test_app')
test_app.__path__ = [os.path.dirname(os.path.abspath(__file__))]
sys.modules['test_app'] = test_app

from django.db import models
from django.test.utils import isolate_apps

with isolate_apps('test_app'):
    class Parent(models.Model):
        name = models.CharField(max_length=20)

        class Meta:
            app_label = 'test_app'

    class LocalAliases(models.Model):
        class Meta:
            app_label = 'test_app'
            ordering = ('pk', '-pk')

    class Child(models.Model):
        option = models.ForeignKey(Parent, models.CASCADE)

        class Meta:
            app_label = 'test_app'
            ordering = ('option', 'option_id', 'option__id', 'option__name')

    case('local_pk_aliases', lambda: [error.id for error in LocalAliases.check()])
    case('concrete_ordering_paths', lambda: [error.id for error in Child.check()])
