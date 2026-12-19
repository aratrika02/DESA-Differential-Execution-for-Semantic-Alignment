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
        class Meta:
            app_label = 'test_app'

    class BareString(models.Model):
        parent = models.ForeignKey(Parent, models.CASCADE)

        class Meta:
            app_label = 'test_app'
            ordering = 'parent__pk'

    class ConflictingOptions(models.Model):
        parent = models.ForeignKey(Parent, models.CASCADE)

        class Meta:
            app_label = 'test_app'
            ordering = ('parent__pk',)
            order_with_respect_to = 'parent'

    case('ordering_as_string', lambda: [error.id for error in BareString.check()])
    case('ordering_option_conflict', lambda: [error.id for error in ConflictingOptions.check()])
