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
from django.test.utils import isolate_apps


def check_ordering(path):
    with isolate_apps('test_app'):
        class Custom(models.Model):
            code = models.CharField(max_length=12, primary_key=True)

            class Meta:
                app_label = 'test_app'

        class Child(models.Model):
            custom = models.ForeignKey(Custom, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        return [error.id for error in Child.check()]


case('custom_pk_alias_check_ids', lambda: check_ordering('custom__pk'))
case('custom_pk_name_check_ids', lambda: check_ordering('custom__code'))
