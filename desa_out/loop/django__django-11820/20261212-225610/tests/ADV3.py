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
from django.contrib import admin


def admin_case():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__pk',)

        class SomeAdmin(admin.ModelAdmin):
            search_fields = ['=option__pk']

        ids = [e.id for e in SomeModel.check()]
        model_admin = SomeAdmin(SomeModel, admin.AdminSite())
        qs, distinct = model_admin.get_search_results(None, SomeModel.objects.all(), '1')
        sql = str(qs.query)
        observe('admin_search_sql_uses_fk_column', 'option_id' in sql)
        return ids


def missing():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__missing',)

        return [e.id for e in SomeModel.check()]


def run_admin():
    observe('admin_model_check_ids', admin_case())


case('admin_case', run_admin)
case('missing_related_check_ids', missing)
