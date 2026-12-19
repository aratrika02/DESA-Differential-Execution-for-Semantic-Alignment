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

live = Note.objects.create(note='before')
stale = Note.objects.create(note='to delete')
Note.objects.filter(pk=stale.pk).delete()
live.note = 'changed'
stale.note = 'must not reappear'

case('deleted_only', lambda: Note.objects.bulk_update([stale], ['note']))
case('live_and_deleted', lambda: Note.objects.bulk_update([live, stale], ['note']))
case('stored_notes', lambda: list(Note.objects.order_by('pk').values_list('note', flat=True)))
