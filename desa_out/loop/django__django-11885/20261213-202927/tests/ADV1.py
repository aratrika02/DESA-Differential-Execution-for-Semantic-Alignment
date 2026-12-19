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
class Parent(models.Model):
    pass
class Child(Parent):
    pass
class Ref(models.Model):
    parent = models.ForeignKey(Parent, models.CASCADE)
class Entry(models.Model):
    created_by = models.ForeignKey(Child, models.CASCADE, related_name='created')
    updated_by = models.ForeignKey(Child, models.CASCADE, related_name='updated')
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.db.models.deletion import Collector
from django.test.utils import CaptureQueriesContext
from reproapp.models import Child, Entry, Ref


def run():
    from reproapp.models import Parent
    with connection.schema_editor() as editor:
        for m in (Parent, Child, Ref, Entry):
            editor.create_model(m)
    c1 = Child.objects.create()
    c2 = Child.objects.create()
    Ref.objects.create(parent_id=c1.pk)
    Entry.objects.bulk_create([
        Entry(pk=1, created_by_id=c1.pk, updated_by_id=c2.pk),
        Entry(pk=2, created_by_id=c2.pk, updated_by_id=c1.pk),
        Entry(pk=3, created_by_id=c1.pk, updated_by_id=c1.pk),
        Entry(pk=4, created_by_id=c2.pk, updated_by_id=c2.pk),
    ])
    collector = Collector(using='default')
    collector.collect([c1], keep_parents=True)
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = collector.delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries).lower()
    tables = re.findall(r'\bdelete\s+from\s+["`\[]?(\w+)', sql)
    observe('entry_deletes', tables.count(Entry._meta.db_table))
    observe('remaining_entries', list(Entry.objects.order_by('pk').values_list('pk', flat=True)))
    observe('remaining_refs', Ref.objects.count())
    observe('deleted_counts', [total, dict(by_model)])


case('collector_keep_parents', lambda: run())
