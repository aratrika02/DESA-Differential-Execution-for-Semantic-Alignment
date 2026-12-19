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

def whole_values_rows():
    source = ContentType.objects.values('app_label').annotate(total_price=Sum('id')).order_by('app_label')
    return [dict(row) if isinstance(row, dict) else type(row).__name__ for row in pickle.loads(pickle.dumps(source))]

def whole_values_list_rows():
    source = ContentType.objects.values_list('model', 'app_label').order_by('id')
    return [[True, list(row)] if isinstance(row, tuple) else [False, type(row).__name__] for row in pickle.loads(pickle.dumps(source))]

case('whole_values_rows', lambda: whole_values_rows())
case('whole_values_list_rows', lambda: whole_values_list_rows())
