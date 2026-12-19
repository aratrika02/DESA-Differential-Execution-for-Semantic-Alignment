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
    misc = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Note)

notes = [Note.objects.create(note=str(i), misc=str(i)) for i in range(10)]
for note in notes:
    note.note = 'test-%s' % note.id

case('bulk_count', lambda: Note.objects.bulk_update(notes, ['note']))
case('saved_values', lambda: list(Note.objects.order_by('pk').values_list('note', flat=True)))
case('update_count', lambda: Note.objects.filter(note__startswith='test-').update(note=models.F('note')))
