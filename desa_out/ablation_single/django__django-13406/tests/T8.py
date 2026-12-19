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

def models_after_restore(with_sum):
    source = ContentType.objects.order_by('id')
    if with_sum:
        source = source.annotate(total_price=Sum('id'))
    target = ContentType.objects.all()
    target.query = pickle.loads(pickle.dumps(source.query))
    rows = []
    for row in target:
        item = [isinstance(row, ContentType), row.pk, row.model]
        if with_sum:
            item.append(row.total_price)
        rows.append(item)
    return rows

case('restored_models', lambda: models_after_restore(False))
case('restored_annotated_models', lambda: models_after_restore(True))
