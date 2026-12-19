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

from django.db import connection, models

class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Note)

stale = Note.objects.create(note='deleted old')
live = Note.objects.create(note='live old')
Note.objects.filter(pk=stale.pk).delete()
stale.note = 'deleted changed'
live.note = 'live changed'

case('deleted_only_count', lambda: Note.objects.bulk_update([stale], ['note']))
case('mixed_count', lambda: Note.objects.bulk_update([stale, live], ['note']))
case('saved_values', lambda: list(Note.objects.order_by('pk').values_list('note', flat=True)))
