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
''')
sys.path.append(app.name)

import django
from django.conf import settings
settings.configure(INSTALLED_APPS=['reproapp'], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, USE_TZ=True)
django.setup()
from django.db import connection
from django.test.utils import CaptureQueriesContext
from reproapp.models import User


def run():
    with connection.schema_editor() as editor:
        editor.create_model(User)
    User.objects.bulk_create([User(pk=1), User(pk=2)])
    with CaptureQueriesContext(connection) as ctx:
        total, by_model = User.objects.filter(pk=1).delete()
    verbs = [q['sql'].split(None, 1)[0].upper() for q in ctx.captured_queries]
    observe('data_statements', sum(verb not in {'BEGIN', 'COMMIT', 'ROLLBACK', 'SAVEPOINT', 'RELEASE', 'END'} for verb in verbs))
    observe('remaining_users', list(User.objects.order_by('pk').values_list('pk', flat=True)))
    observe('deleted_counts', [total, dict(by_model)])


case('delete_filtered_queryset', lambda: run())