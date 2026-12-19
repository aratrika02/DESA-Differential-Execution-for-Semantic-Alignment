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
    created_by = models.ForeignKey(User, models.CASCADE)
    updated_by = models.ForeignKey(User, models.CASCADE)
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import Entry, User


def run():
    with connection.schema_editor() as editor:
        editor.create_model(User)
        editor.create_model(Entry)
    victim = User.objects.create(pk=1)
    User.objects.create(pk=2)
    Entry.objects.bulk_create([Entry(pk=pk, created_by_id=a, updated_by_id=b) for pk, (a, b) in enumerate([(1, 2), (2, 1), (1, 1), (2, 2)], 1)])
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = victim.delete()
    statements = [q['sql'] for q in ctx.captured_queries]
    tables = re.findall(r'\bDELETE\s+FROM\s+["`\[]?(\w+)', '\n'.join(statements).lower())
    observe('entry_deletes', tables.count(Entry._meta.db_table))
    observe('standalone_selects', sum(bool(re.match(r'\s*SELECT\b', sql, re.I)) for sql in statements))
    observe('remaining_rows', {'entries': list(Entry.objects.order_by('pk').values_list('pk', flat=True)), 'users': list(User.objects.order_by('pk').values_list('pk', flat=True))})
    observe('deleted_counts', [total, dict(by_model)])


case('delete_user', lambda: run())