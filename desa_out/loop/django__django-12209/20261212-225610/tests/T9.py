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
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Sample)

def resave():
    sample = Sample.objects.create(name='orig')
    original_key = sample.pk
    sample.name = 'edited'
    sample.save()
    return sample.pk == original_key

case('resave_kept_pk', lambda: resave())
case('rows', lambda: [[str(pk), name] for pk, name in Sample.objects.order_by('pk').values_list('pk', 'name')])
