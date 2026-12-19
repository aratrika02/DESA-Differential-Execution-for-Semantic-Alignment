from desa_obs import case, observe
import os
import re
import sys
import tempfile

sys.dont_write_bytecode = True
app = tempfile.TemporaryDirectory()
pkg = os.path.join(app.name, 'reproapp')
os.makedirs(pkg)
with open(os.path.join(pkg, '__init__.py'), 'w'):
    pass
with open(os.path.join(pkg, 'models.py'), 'w') as f:
    f.write('''from django.db import models
class User(models.Model):
    pass
class Entry(models.Model):
    created_by = models.ForeignKey(User, models.CASCADE, related_name='created')
    updated_by = models.ForeignKey(User, models.CASCADE, related_name='updated')
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import Entry, User


def delete_tables(ctx):
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries).lower()
    return re.findall(r'\bdelete\s+from\s+["`\[]?(\w+)', sql)


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(User)
        editor.create_model(Entry)
    User.objects.bulk_create([User(pk=1), User(pk=2), User(pk=3)])
    Entry.objects.bulk_create([
        Entry(pk=1, created_by_id=1, updated_by_id=2),
        Entry(pk=2, created_by_id=2, updated_by_id=3),
        Entry(pk=3, created_by_id=3, updated_by_id=3),
        Entry(pk=4, created_by_id=1, updated_by_id=1),
        Entry(pk=5, created_by_id=3, updated_by_id=1),
    ])


def single():
    e = Entry.objects.get(pk=5)
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = e.delete()
    observe('single_result', [total, dict(by_model)])
    observe('single_pk', e.pk)
    observe('single_delete_statements', len(delete_tables(ctx)))


def cascade():
    victim = User.objects.get(pk=1)
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = victim.delete()
    observe('cascade_entry_deletes', delete_tables(ctx).count(Entry._meta.db_table))
    observe('cascade_result', [total, dict(by_model)])
    observe('remaining', {'entries': list(Entry.objects.order_by('pk').values_list('pk', flat=True)), 'users': list(User.objects.order_by('pk').values_list('pk', flat=True))})


case('setup', lambda: setup())
case('single', lambda: single())
case('cascade', lambda: cascade())
