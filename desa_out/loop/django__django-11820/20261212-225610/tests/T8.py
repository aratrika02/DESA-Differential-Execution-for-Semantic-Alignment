from desa_obs import case, observe
import os
import sys
import types

import django
from django.conf import settings

settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
test_app = types.ModuleType('test_app')
test_app.__path__ = [os.path.dirname(os.path.abspath(__file__))]
sys.modules['test_app'] = test_app

from django.db import models
from django.db.models.functions import Lower
from django.test.utils import isolate_apps, register_lookup


def check_transform():
    with isolate_apps('test_app'):
        class SomeModel(models.Model):
            test = models.CharField(max_length=100)

            class Meta:
                app_label = 'test_app'
                ordering = ('test__lower',)

        with register_lookup(models.CharField, Lower):
            return [error.id for error in SomeModel.check()]


case('transform_check_ids', lambda: check_transform())
