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
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class Child(models.Model):
            parent = models.ForeignKey(Parent, models.CASCADE)
            number = models.IntegerField()

            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        return [error.id for error in Child.check()]


case('missing_target_field', lambda: ordering_checks('parent__missing_field'))
case('missing_relation', lambda: ordering_checks('missing_related__id'))
case('missing_relation_before_pk', lambda: ordering_checks('missing__pk'))
case('missing_lookup_on_scalar', lambda: ordering_checks('number__missing_field'))
