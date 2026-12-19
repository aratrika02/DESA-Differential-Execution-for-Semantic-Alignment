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

def restored_models():
    source = ContentType.objects.filter(app_label='wood').order_by('id')
    list(source)
    saved_query = pickle.dumps(source.query)
    ContentType.objects.create(app_label='wood', model='baz')
    restored = ContentType.objects.all()
    restored.query = pickle.loads(saved_query)
    return [[isinstance(row, ContentType), row.pk, row.model] for row in restored]

case('restored_models', lambda: restored_models())
