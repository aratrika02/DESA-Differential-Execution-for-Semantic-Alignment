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
from django.db.models.signals import post_save

class Sample(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=1))
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Sample)

key = UUID(int=2)
case('create_original', lambda: Sample.objects.create(id=key, name='orig'))
flags = []

def record_created(sender, created, **kwargs):
    flags.append(created)

post_save.connect(record_created, sender=Sample, weak=False)
case('save_by_field_name', lambda: Sample(id=key, name='edited').save())
observe('created_flags', flags)
