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
    created_by = models.ForeignKey(User, models.CASCADE, related_name='created')
    updated_by = models.ForeignKey(User, models.CASCADE, related_name='updated')
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.db.models.signals import post_delete
from reproapp.models import Entry, User


def run():
    with connection.schema_editor() as editor:
        editor.create_model(User)
        editor.create_model(Entry)
    victim = User.objects.create(pk=1)
    User.objects.create(pk=2)
    Entry.objects.bulk_create([Entry(pk=pk, created_by_id=a, updated_by_id=b) for pk, a, b in [(10, 1, 2), (20, 2, 1), (30, 1, 1), (40, 2, 2)]])
    seen = []

    def remember(sender, instance, **kwargs):
        seen.append(instance.pk)

    post_delete.connect(remember, sender=Entry)
    try:
        victim.delete()
    finally:
        post_delete.disconnect(remember, sender=Entry)
    observe('entry_post_delete_pks', sorted(seen))
    observe('remaining_entries', list(Entry.objects.order_by('pk').values_list('pk', flat=True)))


case('delete_with_entry_listener', lambda: run())