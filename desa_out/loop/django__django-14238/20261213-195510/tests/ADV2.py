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


def w042_default():
    class PlainAuto(models.Model):
        class Meta:
            app_label = 'contenttypes'

    return [w.id for w in PlainAuto._check_default_pk()]


def explicit_fk_db_type():
    class ExplicitParent(models.Model):
        id = MyBigAutoField(primary_key=True)

        class Meta:
            app_label = 'contenttypes'

    class ExplicitChild(models.Model):
        parent = models.ForeignKey(ExplicitParent, models.CASCADE)

        class Meta:
            app_label = 'contenttypes'

    return ExplicitChild._meta.get_field('parent').db_type(connection)


def custom_default():
    with override_settings(DEFAULT_AUTO_FIELD='__main__.MyBigAutoField'):
        class CustParent(models.Model):
            class Meta:
                app_label = 'contenttypes'

        class CustChild(models.Model):
            parent = models.ForeignKey(CustParent, models.CASCADE)

            class Meta:
                app_label = 'contenttypes'

        return {
            'internal_type': CustParent._meta.pk.get_internal_type(),
            'w042': [w.id for w in CustParent._check_default_pk()],
            'fk_db_type': CustChild._meta.get_field('parent').db_type(connection),
            'custom_class': isinstance(CustParent._meta.pk, MyBigAutoField),
        }


case('w042_default', w042_default)
case('explicit_fk_db_type', explicit_fk_db_type)
case('custom_default', custom_default)
