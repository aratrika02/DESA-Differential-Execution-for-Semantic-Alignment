from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')
ContentType.objects.create(app_label='wood', model='baz')

def outer_rows():
    inner = ContentType.objects.filter(app_label='wood').values('id').query
    source = ContentType.objects.filter(id__in=inner).order_by('id')
    restored = ContentType.objects.none()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return [[isinstance(row, ContentType), row.pk, row.model] for row in restored]

case('outer_rows', lambda: outer_rows())
