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
    author = models.ForeignKey(User, models.CASCADE, related_name='authored')
    editor = models.ForeignKey(User, models.CASCADE, related_name='edited')
    reviewer = models.ForeignKey(User, models.CASCADE, related_name='reviewed')
class Audit(models.Model):
    user = models.ForeignKey(User, models.CASCADE)
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import Audit, Entry, User


def ids(model):
    return list(model.objects.order_by('pk').values_list('pk', flat=True))


def run():
    with connection.schema_editor() as editor:
        for model in (User, Entry, Audit):
            editor.create_model(model)
    User.objects.bulk_create([User(pk=i) for i in (1, 2, 3)])
    Entry.objects.bulk_create([Entry(pk=i, author_id=a, editor_id=b, reviewer_id=c) for i, (a, b, c) in enumerate([(1, 3, 3), (3, 2, 3), (3, 3, 2), (3, 3, 3)], 1)])
    Audit.objects.bulk_create([Audit(pk=1, user_id=2), Audit(pk=2, user_id=3)])
    with CaptureQueriesContext(connection) as ctx:
        User.objects.filter(pk__in=[1, 2]).delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries)
    tables = re.findall(r'\bDELETE\s+FROM\s+["`\[]?(\w+)', sql.lower())
    observe('entry_deletes', tables.count(Entry._meta.db_table))
    observe('audit_deletes', tables.count(Audit._meta.db_table))
    observe('remaining_rows', {'entries': ids(Entry), 'audits': ids(Audit), 'users': ids(User)})


case('delete_selected_users', lambda: run())