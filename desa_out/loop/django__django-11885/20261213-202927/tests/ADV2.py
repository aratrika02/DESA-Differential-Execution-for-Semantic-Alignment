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
    name = models.CharField(max_length=10, default='')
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


def entry_deletes(ctx):
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries).lower()
    tables = re.findall(r'\bdelete\s+from\s+["`\[]?(\w+)', sql)
    return tables.count(Entry._meta.db_table)


def ids():
    return list(Entry.objects.order_by('pk').values_list('pk', flat=True))


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(User)
        editor.create_model(Entry)
    User.objects.bulk_create([User(pk=1, name='a'), User(pk=2, name='b'), User(pk=3, name='c')])
    Entry.objects.bulk_create([
        Entry(pk=1, created_by_id=1, updated_by_id=2),
        Entry(pk=2, created_by_id=2, updated_by_id=3),
        Entry(pk=3, created_by_id=3, updated_by_id=3),
        Entry(pk=4, created_by_id=2, updated_by_id=2),
        Entry(pk=5, created_by_id=3, updated_by_id=1),
    ])


def joined_or():
    qs = Entry.objects.filter(created_by__name='a') | Entry.objects.filter(updated_by__name='a')
    total, by_model = qs.delete()
    observe('joined_or_result', [total, dict(by_model)])
    observe('joined_or_remaining', ids())


def plain_or():
    qs = Entry.objects.filter(created_by_id=2) | Entry.objects.filter(updated_by_id=2)
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = qs.delete()
    observe('plain_or_result', [total, dict(by_model)])
    observe('plain_or_entry_deletes', entry_deletes(ctx))


def cascade():
    victim = User.objects.create(pk=10, name='v')
    Entry.objects.bulk_create([
        Entry(pk=20, created_by_id=10, updated_by_id=3),
        Entry(pk=21, created_by_id=3, updated_by_id=10),
        Entry(pk=22, created_by_id=10, updated_by_id=10),
    ])
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = victim.delete()
    observe('cascade_entry_deletes', entry_deletes(ctx))
    observe('cascade_result', [total, dict(by_model)])
    observe('cascade_remaining', ids())


case('setup', lambda: setup())
case('joined_or', lambda: joined_or())
case('plain_or', lambda: plain_or())
case('cascade', lambda: cascade())
