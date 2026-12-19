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

def restored():
    source = ContentType.objects.order_by('id').values('app_label')
    target = ContentType.objects.all()
    target.query = pickle.loads(pickle.dumps(source.query))
    return target

def plain(row):
    return dict(row) if isinstance(row, dict) else type(row).__name__

case('projected_rows', lambda: [plain(row) for row in restored()])
case('projection_repr', lambda: repr(restored()))
