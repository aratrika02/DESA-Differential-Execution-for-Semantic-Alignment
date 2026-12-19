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

from django.db import connection, models
from django.test.utils import isolate_apps


def query_related_pk():
    with isolate_apps('test_app'):
        class Parent(models.Model):
            class Meta:
                app_label = 'test_app'

        class SomeModel(models.Model):
            option = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('option__pk',)

        with connection.schema_editor() as editor:
            editor.create_model(Parent)
            editor.create_model(SomeModel)
        for pk in (2, 1):
            Parent.objects.create(pk=pk)
            SomeModel.objects.create(option_id=pk)
        observe('default_option_ids', list(SomeModel.objects.values_list('option_id', flat=True)))
        return list(SomeModel.objects.order_by('-option__pk').values_list('option_id', flat=True))


case('descending_option_ids', lambda: query_related_pk())
