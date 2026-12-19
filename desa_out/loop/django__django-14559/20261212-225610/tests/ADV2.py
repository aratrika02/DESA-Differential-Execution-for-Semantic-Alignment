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

created = Note.objects.bulk_create([Note(note='n%d' % i, misc='x') for i in range(7)])
observe('created_len', len(created))

notes = list(Note.objects.order_by('pk'))
for i, n in enumerate(notes):
    n.note = 'a%d' % i
    n.misc = 'm%d' % i

case('multi_batch_two_fields', lambda: Note.objects.bulk_update(notes, ['note', 'misc'], batch_size=3))
case('saved_values', lambda: [[n, m] for n, m in Note.objects.order_by('pk').values_list('note', 'misc')])

for n in notes[:4]:
    n.misc = 'changed'
case('subset_count', lambda: Note.objects.bulk_update(notes[:4], ['misc']))
case('unsaved_pk', lambda: Note.objects.bulk_update([Note(note='z', misc='z')], ['note']))
