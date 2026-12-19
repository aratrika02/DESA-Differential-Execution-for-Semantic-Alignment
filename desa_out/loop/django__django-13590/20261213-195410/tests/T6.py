from desa_obs import case, observe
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
from django.db.models import F

class MyModel(models.Model):
    floor = models.IntegerField()

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk, floor in ((1, 3), (2, 3), (3, 2), (4, 5), (5, 5)):
    MyModel.objects.create(pk=pk, floor=floor)

case('mixed_tuple_range_ids', lambda: list(MyModel.objects.filter(
    id__range=(F('floor') - 1, 4),
).order_by('pk').values_list('pk', flat=True)))
