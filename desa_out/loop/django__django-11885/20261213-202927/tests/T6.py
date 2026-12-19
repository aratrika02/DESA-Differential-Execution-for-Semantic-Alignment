from desa_obs import case, observe
import os
import re
import sys
import tempfile
from math import ceil

sys.dont_write_bytecode = True
app = tempfile.TemporaryDirectory()
pkg = os.path.join(app.name, 'reproapp')
os.makedirs(pkg)
with open(os.path.join(pkg, '__init__.py'), 'w'):
    pass
with open(os.path.join(pkg, 'models.py'), 'w') as f:
    f.write('''from django.db import models
class Avatar(models.Model):
    desc = models.TextField(null=True)
class User(models.Model):
    avatar = models.ForeignKey(Avatar, models.CASCADE, null=True)
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import Avatar, User


def run():
    with connection.schema_editor() as editor:
        editor.create_model(Avatar)
        editor.create_model(User)
    avatars = [Avatar(pk=i) for i in range(1, 2001)]
    Avatar.objects.bulk_create(avatars)
    User.objects.bulk_create([User(pk=1, avatar_id=1), User(pk=2, avatar_id=2000), User(pk=3)])
    batch_size = max(connection.ops.bulk_batch_size(['pk'], avatars), 1)
    with CaptureQueriesContext(connection) as ctx:
        Avatar.objects.all().delete()
    sql = '\n'.join(q['sql'] for q in ctx.captured_queries)
    tables = re.findall(r'\bDELETE\s+FROM\s+["`\[]?(\w+)', sql.lower())
    observe('one_related_delete_per_batch', tables.count(User._meta.db_table) == ceil(len(avatars) / batch_size))
    observe('remaining_avatars', Avatar.objects.count())
    observe('remaining_users', list(User.objects.order_by('pk').values_list('pk', flat=True)))


case('delete_large_avatar_queryset', lambda: run())