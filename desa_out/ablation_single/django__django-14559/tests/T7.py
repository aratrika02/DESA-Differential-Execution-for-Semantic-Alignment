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

notes = [Note.objects.create(note='ready', misc='included') for _ in range(2)]
excluded = Note.objects.create(note='outside', misc='excluded')
excluded.note = 'ready'
selected = Note.objects.filter(misc='included')

case('bulk_matched', lambda: selected.bulk_update(notes + [excluded], ['note']))
case('update_matched', lambda: selected.update(note='ready'))
case('excluded_note', lambda: Note.objects.get(pk=excluded.pk).note)
