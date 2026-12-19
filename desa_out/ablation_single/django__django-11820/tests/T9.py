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
    class RelationModel(models.Model):
        class Meta:
            app_label = 'test_app'

    class ByManyToMany(models.Model):
        relation = models.ManyToManyField(RelationModel)

        class Meta:
            app_label = 'test_app'
            ordering = ['relation']

    class ByMissingField(models.Model):
        class Meta:
            app_label = 'test_app'
            ordering = ('missing_field',)

    case('direct_many_to_many', lambda: [error.id for error in ByManyToMany.check()])
    case('missing_direct_field', lambda: [error.id for error in ByMissingField.check()])
