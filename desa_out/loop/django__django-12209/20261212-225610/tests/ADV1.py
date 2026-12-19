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


class PBase(models.Model):
    id = models.UUIDField(primary_key=True, default=lambda: UUID(int=next(keys)))
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'


class PChild(PBase):
    extra = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(PBase)
    editor.create_model(PChild)

case('create_child', lambda: PChild.objects.create(name='orig', extra='x'))
case('save_existing_child', lambda: PChild(id=UUID(int=1), name='new', extra='y').save())
case('rows', lambda: [[str(i), n, e] for i, n, e in PChild.objects.order_by('id').values_list('id', 'name', 'extra')])
case('parent_count', lambda: PBase.objects.count())
