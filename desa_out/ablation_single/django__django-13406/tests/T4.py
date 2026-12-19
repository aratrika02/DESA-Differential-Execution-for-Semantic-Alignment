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
from django.db.models import Sum

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(id=1, app_label='wood', model='foo')
ContentType.objects.create(id=2, app_label='plastic', model='bar')
ContentType.objects.create(id=3, app_label='wood', model='baz')

source = ContentType.objects.values_list('app_label').annotate(total_price=Sum('id')).order_by('app_label')

def restored():
    target = ContentType.objects.all()
    target.query = pickle.loads(pickle.dumps(source.query))
    return target

def plain(row):
    if isinstance(row, tuple):
        return list(row)
    if isinstance(row, dict):
        return dict(row)
    return type(row).__name__

case('original_tuple_rows', lambda: [list(row) if isinstance(row, tuple) else type(row).__name__ for row in source])
case('restored_projection', lambda: [plain(row) for row in restored()])
case('restored_projection_repr', lambda: repr(restored()))
