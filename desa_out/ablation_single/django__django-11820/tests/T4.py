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


def ordering_checks(path):
    with isolate_apps('test_app'):
        class Parent2(models.Model):
            class Meta:
                app_label = 'test_app'

        class Parent1(models.Model):
            parent2 = models.ForeignKey(Parent2, models.CASCADE)

            class Meta:
                app_label = 'test_app'

        class Child(models.Model):
            parent1 = models.ForeignKey(Parent1, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        return [error.id for error in Child.check()]


case('two_hop_pk', lambda: ordering_checks('parent1__parent2__pk'))
case('two_hop_missing_field', lambda: ordering_checks('parent1__parent2__missing_field'))
