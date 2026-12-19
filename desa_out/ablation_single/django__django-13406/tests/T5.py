from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
import django
django.setup()
from django.contrib.contenttypes.models import ContentType
from django.db import connection

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(id=1, app_label='wood', model='foo')
ContentType.objects.create(id=2, app_label='plastic', model='bar')

base = ContentType.objects.order_by('id')
flat = base.values_list('app_label', flat=True)
named = base.values_list('app_label', named=True)

def projected_value(row):
    if isinstance(row, str):
        return row
    if isinstance(row, dict) and set(row) == {'app_label'}:
        return row['app_label']
    if isinstance(row, tuple) and len(row) == 1:
        return row[0]
    return type(row).__name__

def restored_values(source):
    target = ContentType.objects.all()
    target.query = pickle.loads(pickle.dumps(source.query))
    return [projected_value(row) for row in target]

case('direct_flat', lambda: [row if isinstance(row, str) else type(row).__name__ for row in flat])
case('direct_named', lambda: [[isinstance(row, tuple), row.app_label] for row in named])
case('restored_flat_values', lambda: restored_values(flat))
case('restored_named_values', lambda: restored_values(named))
