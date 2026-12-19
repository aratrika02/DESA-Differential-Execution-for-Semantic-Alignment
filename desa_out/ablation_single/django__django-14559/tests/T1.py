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

from django.db import connection, models, transaction

class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Note)

notes = [Note.objects.create(note=str(i), misc=str(i)) for i in range(10)]
for i, note in enumerate(notes):
    note.note = 'test-%s' % i

with transaction.atomic():
    start = len(connection.queries)
    case('matched', lambda: Note.objects.bulk_update(notes, ['note']))
    observe('queries', len(connection.queries) - start)
case('stored_notes', lambda: list(Note.objects.order_by('pk').values_list('note', flat=True)))
