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


def check_mixed_ordering():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__pk', 'option__missing')

        messages = [error.msg for error in SomeModel.check() if error.id == 'models.E015']
        observe('e015_names_valid_path', any('option__pk' in message for message in messages))
        observe('e015_names_missing_path', any('option__missing' in message for message in messages))


case('mixed_ordering', lambda: check_mixed_ordering())
