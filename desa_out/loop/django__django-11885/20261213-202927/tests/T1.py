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
    victim = Person.objects.create(pk=1)
    Person.objects.create(pk=2)
    Person.objects.create(pk=3)
    through = Person.friends.through
    through.objects.bulk_create([through(from_person_id=a, to_person_id=b) for a, b in [(1, 2), (2, 1), (1, 1), (2, 3)]])
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = victim.delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries)
    tables = re.findall(r'\bDELETE\s+FROM\s+["`\[]?(\w+)', sql.lower())
    observe('through_deletes', tables.count(through._meta.db_table))
    observe('person_deletes', tables.count(Person._meta.db_table))
    observe('remaining_links', [list(pair) for pair in through.objects.order_by('pk').values_list('from_person_id', 'to_person_id')])
    observe('deleted_counts', [total, dict(by_model)])


case('delete_person', lambda: run())