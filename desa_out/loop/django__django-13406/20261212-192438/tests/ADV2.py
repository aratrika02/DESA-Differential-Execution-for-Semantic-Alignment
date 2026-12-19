from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models.functions import Lower

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='Foo')
ContentType.objects.create(app_label='plastic', model='Bar')
ContentType.objects.create(app_label='wood', model='Baz')

def extra_source():
    return ContentType.objects.extra(select={'one': '1'}).values('app_label', 'one').order_by('id')

def expr_source():
    return ContentType.objects.values('app_label', low=Lower('model')).order_by('id')

def shape(rows):
    return [dict(r) if isinstance(r, dict) else type(r).__name__ for r in rows]

def restore(src):
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(src().query))
    return shape(restored)

case('original_expr_rows', lambda: shape(expr_source()))
case('restored_extra_rows', lambda: restore(extra_source))
case('restored_expr_rows', lambda: restore(expr_source))
