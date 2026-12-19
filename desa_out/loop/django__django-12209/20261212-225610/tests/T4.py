from desa_obs import case, observe
import sys
from uuid import UUID

sys.dont_write_bytecode = True
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()
from django.db import connection, models

class Sample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Sample)

sample = Sample()

def save_and_count():
    before = len(connection.queries)
    sample.save()
    return len(connection.queries) - before

case('save_query_count', lambda: save_and_count())
case('stored_pks', lambda: [str(pk) for pk in Sample.objects.order_by('pk').values_list('pk', flat=True)])
