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

def frozen_rows(pk, use_tuples):
    source = ContentType.objects.filter(pk=pk)
    source = source.values_list('model', 'app_label') if use_tuples else source.values('app_label')
    saved = pickle.dumps(source)
    ContentType.objects.filter(pk=pk).update(app_label='stone')
    rows = pickle.loads(saved)
    if use_tuples:
        return [list(row) if isinstance(row, tuple) else type(row).__name__ for row in rows]
    return [dict(row) if isinstance(row, dict) else type(row).__name__ for row in rows]

case('pickled_values_queryset', lambda: frozen_rows(1, False))
case('pickled_values_list_queryset', lambda: frozen_rows(2, True))
