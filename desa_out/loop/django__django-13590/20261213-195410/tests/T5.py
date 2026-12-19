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

class MyModel(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk in (-1, 1, 2, 3):
    MyModel.objects.create(pk=pk, name=str(pk))

def matching_ids(bounds):
    return list(MyModel.objects.filter(id__range=bounds).order_by('pk')
                .values_list('pk', flat=True))

case('tuple_range_ids', lambda: matching_ids((1, 2)))
case('list_range_ids', lambda: matching_ids([1, 2]))
