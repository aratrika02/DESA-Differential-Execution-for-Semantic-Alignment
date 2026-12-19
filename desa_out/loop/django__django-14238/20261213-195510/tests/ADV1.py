from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    DEFAULT_AUTO_FIELD='__main__.MyBigAutoField',
)
django.setup()

from django.db import models, connection


class MyBigAutoField(models.BigAutoField):
    pass


_cache = {}


def get_models():
    if not _cache:
        class Parent(models.Model):
            class Meta:
                app_label = 'testapp'

        class Child(models.Model):
            parent = models.ForeignKey(Parent, models.CASCADE)

            class Meta:
                app_label = 'testapp'

        _cache['Parent'] = Parent
        _cache['Child'] = Child
    return _cache['Parent'], _cache['Child']


def pk_internal_type():
    parent, child = get_models()
    return parent._meta.pk.get_internal_type()


def fk_db_type():
    parent, child = get_models()
    return child._meta.get_field('parent').db_type(connection)


def check_default_pk():
    parent, child = get_models()
    return [w.id for w in parent._check_default_pk()]


case('pk_internal_type', pk_internal_type)
case('fk_db_type', fk_db_type)
case('check_default_pk', check_default_pk)
