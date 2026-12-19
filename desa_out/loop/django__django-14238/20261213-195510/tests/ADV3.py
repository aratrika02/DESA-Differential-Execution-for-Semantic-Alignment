from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models, connection
from django.test import override_settings


class MyBigAutoField(models.BigAutoField):
    pass


class MySmallAutoField(models.SmallAutoField):
    pass


def explicit_small_fk():
    class ExpSmallParent(models.Model):
        id = MySmallAutoField(primary_key=True)

        class Meta:
            app_label = 'testapp'

    class ExpSmallChild(models.Model):
        parent = models.ForeignKey(ExpSmallParent, models.CASCADE)

        class Meta:
            app_label = 'testapp'

    return {
        'internal_type': ExpSmallParent._meta.pk.get_internal_type(),
        'fk_db_type': ExpSmallChild._meta.get_field('parent').db_type(connection),
    }


def small_default():
    with override_settings(DEFAULT_AUTO_FIELD='__main__.MySmallAutoField'):
        class SmParent(models.Model):
            class Meta:
                app_label = 'testapp'

        class SmChild(models.Model):
            parent = models.ForeignKey(SmParent, models.CASCADE)

            class Meta:
                app_label = 'testapp'

        return {
            'custom_class': isinstance(SmParent._meta.pk, MySmallAutoField),
            'internal_type': SmParent._meta.pk.get_internal_type(),
            'fk_db_type': SmChild._meta.get_field('parent').db_type(connection),
            'w042': [w.id for w in SmParent._check_default_pk()],
        }


def big_default():
    with override_settings(DEFAULT_AUTO_FIELD='__main__.MyBigAutoField'):
        class BgParent(models.Model):
            class Meta:
                app_label = 'testapp'

        class BgChild(models.Model):
            parent = models.ForeignKey(BgParent, models.CASCADE)

            class Meta:
                app_label = 'testapp'

        return {
            'custom_class': isinstance(BgParent._meta.pk, MyBigAutoField),
            'internal_type': BgParent._meta.pk.get_internal_type(),
            'fk_db_type': BgChild._meta.get_field('parent').db_type(connection),
            'w042': [w.id for w in BgParent._check_default_pk()],
        }


case('explicit_small_fk', explicit_small_fk)
case('small_default', small_default)
case('big_default', big_default)
