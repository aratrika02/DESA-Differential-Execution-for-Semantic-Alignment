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

def project(row):
    if isinstance(row, dict) and set(row) == {'app_label', 'total_price'}:
        return [row['app_label'], row['total_price']]
    if isinstance(row, tuple):
        return list(row)
    return type(row).__name__

def grouped_projection():
    source = ContentType.objects.values_list('app_label').annotate(total_price=Sum('id')).order_by('app_label')
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return [project(row) for row in restored]

case('grouped_projection', lambda: grouped_projection())
