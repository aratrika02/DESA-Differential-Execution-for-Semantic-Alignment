from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import Sum

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')
ContentType.objects.create(app_label='wood', model='baz')

def restore():
    source = ContentType.objects.values('app_label').annotate(total_price=Sum('id')).order_by('app_label')
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return restored

def row_kind(row):
    return 'dict' if isinstance(row, dict) else type(row).__name__

case('first_row_kind', lambda: row_kind(restore()[0]))
case('grouped_rows', lambda: [dict(row) if isinstance(row, dict) else row_kind(row) for row in restore()])
