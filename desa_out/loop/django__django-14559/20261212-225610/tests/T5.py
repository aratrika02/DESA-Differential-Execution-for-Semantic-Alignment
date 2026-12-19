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

first = Note.objects.create(note='old')
second = Note.objects.get(pk=first.pk)
first.note = 'first'
second.note = 'second'

case('duplicate_count', lambda: Note.objects.bulk_update([first, second], ['note'], batch_size=2))
case('saved_value', lambda: Note.objects.get(pk=first.pk).note)
