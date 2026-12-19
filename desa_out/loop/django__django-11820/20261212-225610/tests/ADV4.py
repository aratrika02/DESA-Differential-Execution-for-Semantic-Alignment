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


def reverse_check(path, name):
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'

        observe(name, 'models.E015' in [e.id for e in Parent.check()])


def queries():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'

        sql = str(Parent.objects.filter(somemodel__pk=1).query)
        observe('reverse_filter_has_where', 'WHERE' in sql)
        try:
            SomeModel.objects.filter(option__missing=1)
            observe('missing_field_filter_error', 'NoError')
        except Exception as exc:
            observe('missing_field_filter_error', type(exc).__name__)


case('reverse_pk', lambda: reverse_check('somemodel__pk', 'reverse_pk_check_has_e015'))
case('reverse_missing', lambda: reverse_check('somemodel__missing_field', 'reverse_missing_check_has_e015'))
case('queries', queries)
