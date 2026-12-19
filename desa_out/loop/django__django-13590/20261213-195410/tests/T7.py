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
    lower_bound = models.IntegerField()
    upper_bound = models.IntegerField()

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk, lower, upper in ((1, 2, 4), (2, 2, 3), (3, 2, 3), (4, 1, 3)):
    MyModel.objects.create(pk=pk, lower_bound=lower, upper_bound=upper)

def matching_ids(lookup):
    return list(lookup(id__range=[F('lower_bound'), F('upper_bound')])
                .order_by('pk').values_list('pk', flat=True))

case('list_expression_filter_ids', lambda: matching_ids(MyModel.objects.filter))
case('list_expression_exclude_ids', lambda: matching_ids(MyModel.objects.exclude))
