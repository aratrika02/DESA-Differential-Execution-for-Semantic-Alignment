from desa_obs import case, observe
import sys
from itertools import count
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

keys = count(1)

class Sample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=next(keys)))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Sample)

case('create_original', lambda: Sample.objects.create(name='orig'))
case('save_replacement', lambda: Sample(pk=UUID(int=1), name='Test 1').save())
case('rows', lambda: [[str(pk), name] for pk, name in Sample.objects.order_by('pk').values_list('pk', 'name')])
