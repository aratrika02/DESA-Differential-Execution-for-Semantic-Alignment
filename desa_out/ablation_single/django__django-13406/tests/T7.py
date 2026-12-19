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

def restore_in(use_query, label):
    inner = ContentType.objects.filter(app_label='wood')
    rhs = inner.values('id').query if use_query else inner
    source = ContentType.objects.filter(id__in=rhs).order_by('id')
    target = ContentType.objects.none()
    start = len(connection.queries)
    target.query = pickle.loads(pickle.dumps(source.query))
    observe(label + '_setup_queries', len(connection.queries) - start)
    return [[isinstance(row, ContentType), row.pk, row.model] for row in target]

case('queryset_rhs_rows', lambda: restore_in(False, 'queryset_rhs'))
case('query_rhs_rows', lambda: restore_in(True, 'query_rhs'))
