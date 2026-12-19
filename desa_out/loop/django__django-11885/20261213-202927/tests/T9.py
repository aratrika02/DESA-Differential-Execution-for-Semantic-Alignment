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
class Person(models.Model):
    friends = models.ManyToManyField('self')
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import Person


def run():
    with connection.schema_editor() as editor:
        editor.create_model(Person)
    person = Person.objects.create(pk=1)
    person.friends.add(Person.objects.create(pk=2))
    with CaptureQueriesContext(connection) as ctx:
        person.delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries).lower()
    tables = re.findall(r'\bdelete\s+from\s+(?:["`\[]?\w+["`\]]?\s*\.\s*)?["`\[]?(\w+)', sql)
    observe('friendship_deletes', tables.count(Person.friends.through._meta.db_table))
    observe('person_deletes', tables.count(Person._meta.db_table))


case('delete_person_with_friendship', lambda: run())