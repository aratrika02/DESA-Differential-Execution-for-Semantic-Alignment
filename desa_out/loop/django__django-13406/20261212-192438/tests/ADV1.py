from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import Count

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')
ContentType.objects.create(app_label='wood', model='baz')

def source():
    return ContentType.objects.annotate(n=Count('id')).values('app_label', 'n').order_by('id')

def shape(rows):
    return [dict(r) if isinstance(r, dict) else type(r).__name__ for r in rows]

def restored_rows():
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source().query))
    return shape(restored)

case('original_rows', lambda: shape(source()))
case('restored_rows', restored_rows)
