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

def projected_rows():
    source = ContentType.objects.values('app_label').order_by('id')
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return [dict(row) if isinstance(row, dict) else type(row).__name__ for row in restored]

case('projected_rows', lambda: projected_rows())
