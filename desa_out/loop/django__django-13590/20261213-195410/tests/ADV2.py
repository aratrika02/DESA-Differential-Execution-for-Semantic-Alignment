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
from django.db.models import Q


class MyModel(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk in range(1, 6):
    MyModel.objects.create(pk=pk, name=str(pk))

Range = namedtuple('Range', ['near', 'far'])


def ids(q):
    return list(MyModel.objects.filter(q).order_by('pk').values_list('pk', flat=True))


case('or_ids', lambda: ids(Q(id__range=Range(1, 1)) | Q(id__range=Range(4, 5))))
case('negated_and_ids', lambda: ids(~Q(id__range=Range(2, 4)) & Q(id__gt=1)))
case('plain_or_ids', lambda: ids(Q(id__range=(1, 1)) | Q(id__range=(4, 5))))
