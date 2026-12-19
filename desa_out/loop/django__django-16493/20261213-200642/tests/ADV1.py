from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    MEDIA_ROOT='/tmp/media',
    USE_TZ=True,
)
django.setup()

from django.core.files.storage import default_storage
from django.db import models
from django.db.migrations.state import ModelState


def get_storage():
    return default_storage


def from_model_check():
    class DefaultCallableDoc(models.Model):
        file = models.FileField(storage=get_storage)

        class Meta:
            app_label = 'uploads'

    state = ModelState.from_model(DefaultCallableDoc)
    return state.fields['file'].deconstruct()[3].get('storage') is get_storage


def eq_check():
    s1 = ModelState('uploads', 'Doc', [
        ('id', models.AutoField(primary_key=True)),
        ('file', models.FileField(storage=get_storage)),
    ])
    s2 = ModelState('uploads', 'Doc', [
        ('id', models.AutoField(primary_key=True)),
        ('file', models.FileField()),
    ])
    return s1 != s2


case('from_model_keeps_callable', from_model_check)
case('states_differ_from_plain_filefield', eq_check)
