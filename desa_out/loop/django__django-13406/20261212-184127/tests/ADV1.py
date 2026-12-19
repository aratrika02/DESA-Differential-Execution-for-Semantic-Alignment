from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models.functions import Upper

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')


def restore(source):
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return restored


def kind(row):
    return dict(row) if isinstance(row, dict) else type(row).__name__


def values_all_rows():
    src = ContentType.objects.values().order_by('id')
    return [kind(r) for r in restore(src)]


def values_expr_rows():
    src = ContentType.objects.values('model', shout=Upper('app_label')).order_by('id')
    return [kind(r) for r in restore(src)]


case('values_all_rows', lambda: values_all_rows())
case('values_expr_rows', lambda: values_expr_rows())
