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
        class SomeModel(models.Model):
            test = models.IntegerField()

            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        return [error.id for error in SomeModel.check()]


case('missing_prefix_pk_check_ids', lambda: check_ordering('missing__pk'))
case('missing_prefix_id_check_ids', lambda: check_ordering('missing_related__id'))
