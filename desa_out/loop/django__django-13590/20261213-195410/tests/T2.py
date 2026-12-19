from desa_obs import case, observe
from collections import namedtuple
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
    center = models.IntegerField()

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk, center in ((1, 3), (2, 3), (3, 3), (4, 3), (5, 3), (6, 7)):
    MyModel.objects.create(pk=pk, center=center)

Range = namedtuple('Range', ['near', 'far'])
case('expression_range_ids', lambda: list(MyModel.objects.filter(
    id__range=Range(F('center') - 1, F('center') + 1),
).order_by('pk').values_list('pk', flat=True)))
