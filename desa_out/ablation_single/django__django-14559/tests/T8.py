from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=False,
)
django.setup()

from django.db import models

class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

case('no_fields', lambda: Note.objects.bulk_update([], []))
case('negative_batch', lambda: Note.objects.bulk_update([], ['note'], batch_size=-1))
case('unknown_field', lambda: Note.objects.bulk_update([], ['nonexistent']))
case('primary_key_field', lambda: Note.objects.bulk_update([], ['id']))
