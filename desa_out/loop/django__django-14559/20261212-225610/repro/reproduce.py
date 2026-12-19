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

result = Note.objects.bulk_update(notes, ['note'])
print('bulk_update() returned: %r' % (result,))

# Sanity check: the rows really were updated.
updated = Note.objects.filter(note__startswith='test-').count()
print('rows actually updated: %r' % (updated,))

# Compare with update(), which returns the number of rows matched.
matched = Note.objects.filter(note__startswith='test-').update(note=models.F('note'))
print('update() returned: %r' % (matched,))

if result is None:
    print('bulk_update() returned None instead of the number of rows matched (%d).' % updated)
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
