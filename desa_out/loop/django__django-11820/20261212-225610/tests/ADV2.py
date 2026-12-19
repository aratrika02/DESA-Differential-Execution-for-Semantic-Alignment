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


def mti(path):
    with isolate_apps('test_app'):
        class Base(models.Model):
            class Meta:
                app_label = 'test_app'

        class Child(Base):
            class Meta:
                app_label = 'test_app'

        class Item(models.Model):
            child = models.ForeignKey(Child, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = (path,)

        return [e.id for e in Item.check()]


def o2o():
    with isolate_apps('test_app'):
        class Owner(models.Model):
            class Meta:
                app_label = 'test_app'

        class Profile(models.Model):
            owner = models.OneToOneField(Owner, models.CASCADE, primary_key=True)

            class Meta:
                app_label = 'test_app'

        class Holder(models.Model):
            single = models.OneToOneField(Profile, models.CASCADE)

            class Meta:
                app_label = 'test_app'
                ordering = ('-single__pk',)

        return [e.id for e in Holder.check()]


def mti_sql():
    with isolate_apps('test_app'):
        class Base(models.Model):
            class Meta:
                app_label = 'test_app'

        class Child(Base):
            class Meta:
                app_label = 'test_app'

        class Item(models.Model):
            child = models.ForeignKey(Child, models.CASCADE)

            class Meta:
                app_label = 'test_app'

        sql = str(Item.objects.order_by('child__pk').query)
        observe('mti_order_by_sql_has_order', 'ORDER BY' in sql)


case('mti_pk_check_ids', lambda: mti('child__pk'))
case('o2o_pk_check_ids', lambda: o2o())
case('mti_missing_check_ids', lambda: mti('child__missing_field'))
case('mti_sql', lambda: mti_sql())
