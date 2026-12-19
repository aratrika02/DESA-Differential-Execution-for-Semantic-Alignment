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

def current_filtered_groups():
    source = ContentType.objects.values('app_label').annotate(total_price=Sum('id'))
    saved = pickle.dumps(source.query)
    ContentType.objects.create(id=3, app_label='wood', model='baz')
    target = ContentType.objects.all()
    target.query = pickle.loads(saved)
    filtered = target.filter(total_price__gt=2).order_by('app_label')
    return [dict(row) if isinstance(row, dict) else type(row).__name__ for row in filtered]

case('current_filtered_groups', lambda: current_filtered_groups())
