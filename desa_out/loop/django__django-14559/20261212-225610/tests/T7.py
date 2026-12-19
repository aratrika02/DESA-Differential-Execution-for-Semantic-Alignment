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

notes = [Note.objects.create(note='old-%d' % i, misc=group)
         for i, group in enumerate(['eligible', 'excluded', 'eligible', 'eligible'])]
for i, note in enumerate(notes[:3]):
    note.note = 'new-%d' % i

case('filtered_count', lambda: Note.objects.filter(misc='eligible').bulk_update(notes[:3], ['note']))
case('saved_values', lambda: list(Note.objects.order_by('pk').values_list('note', flat=True)))
