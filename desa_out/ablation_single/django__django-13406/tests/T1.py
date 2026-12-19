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

prices = ContentType.objects.values('app_label').annotate(total_price=Sum('id')).order_by('app_label')

def restored():
    target = ContentType.objects.all()
    target.query = pickle.loads(pickle.dumps(prices.query))
    return target

def plain(row):
    return dict(row) if isinstance(row, dict) else type(row).__name__

case('original_rows', lambda: [plain(row) for row in prices])
case('restored_first', lambda: plain(restored()[0]))
case('restored_rows', lambda: [plain(row) for row in restored()])
case('restored_repr', lambda: repr(restored()))
