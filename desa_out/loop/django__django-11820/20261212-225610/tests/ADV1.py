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
from django.core.checks.model_checks import check_all_models


def all_models():
    with isolate_apps('test_app') as apps:
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class GoodModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__pk',)

        class BadModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__missing',)

        errors = check_all_models(app_configs=list(apps.get_app_configs()))
        observe('all_models_good_ids', [e.id for e in errors if e.obj is GoodModel])
        observe('all_models_missing_ids', [e.id for e in errors if e.obj is BadModel])
        sql = str(GoodModel.objects.filter(option__pk=1).query)
        observe('filter_sql_uses_fk_column', 'option_id' in sql)


def direct():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('-option__pk',)

        return [e.id for e in SomeModel._check_ordering()]


case('all_models', lambda: all_models())
case('direct_ordering_ids', lambda: direct())
