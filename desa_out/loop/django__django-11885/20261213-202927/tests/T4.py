from desa_obs import case, observe
import os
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
    owner = models.ForeignKey(User, models.CASCADE, related_name='owned')
    editor = models.ForeignKey(User, models.SET_NULL, null=True, related_name='edited')
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from reproapp.models import Entry, User


def run():
    with connection.schema_editor() as editor:
        editor.create_model(User)
        editor.create_model(Entry)
    victim = User.objects.create(pk=1)
    User.objects.create(pk=2)
    Entry.objects.bulk_create([Entry(pk=1, owner_id=1, editor_id=2), Entry(pk=2, owner_id=2, editor_id=1), Entry(pk=3, owner_id=2, editor_id=2)])
    total, by_model = victim.delete()
    observe('remaining_entries', [list(row) for row in Entry.objects.order_by('pk').values_list('pk', 'owner_id', 'editor_id')])
    observe('deleted_counts', [total, dict(by_model)])


case('delete_with_mixed_policies', lambda: run())