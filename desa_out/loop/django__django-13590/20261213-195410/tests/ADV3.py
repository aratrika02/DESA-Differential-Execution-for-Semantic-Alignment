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
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk in range(1, 6):
    MyModel.objects.create(pk=pk, name=str(pk))

Range = namedtuple('Range', ['near', 'far'])


def ids(bounds):
    qs = MyModel.objects.annotate(double=F('id') * 2).filter(double__range=bounds)
    return list(qs.order_by('pk').values_list('pk', flat=True))


case('annotation_namedtuple_ids', lambda: ids(Range(2, 4)))
case('annotation_plain_tuple_ids', lambda: ids((2, 4)))
