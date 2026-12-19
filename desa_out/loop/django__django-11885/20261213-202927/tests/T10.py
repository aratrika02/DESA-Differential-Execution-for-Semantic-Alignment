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
    user = User.objects.create(pk=1)
    Entry.objects.create(pk=1, created_by=user, updated_by=user)
    with CaptureQueriesContext(connection) as ctx:
        user.delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries).lower()
    tables = re.findall(r'\bdelete\s+from\s+(?:["`\[]?\w+["`\]]?\s*\.\s*)?["`\[]?(\w+)', sql)
    observe('entry_deletes', tables.count(Entry._meta.db_table))
    observe('user_deletes', tables.count(User._meta.db_table))


case('delete_user_with_two_entry_relations', lambda: run())