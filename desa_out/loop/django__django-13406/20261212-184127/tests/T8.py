from desa_obs import case, observe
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

def named_rows():
    rows = ContentType.objects.values_list('model', 'app_label', named=True).order_by('id')
    return [[isinstance(row, tuple), list(row), row.model, row.app_label] for row in rows]

case('flat_rows', lambda: list(ContentType.objects.values_list('app_label', flat=True).order_by('id')))
case('named_rows', lambda: named_rows())
