from desa_obs import case, observe
import pickle
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'], USE_TZ=True)
import django
django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import Sum

with connection.schema_editor() as editor:
    editor.create_model(ContentType)
ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')
ContentType.objects.create(app_label='wood', model='baz')

def restored_repr():
    source = ContentType.objects.values('app_label').annotate(total_price=Sum('id')).order_by('app_label')
    restored = ContentType.objects.all()
    restored.query = pickle.loads(pickle.dumps(source.query))
    return repr(restored)

case('restored_repr', lambda: restored_repr())
