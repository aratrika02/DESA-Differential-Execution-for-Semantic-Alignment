from desa_obs import case, observe
from collections import namedtuple
from datetime import date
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
    pub_date = models.DateField()

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk, day in enumerate((date(2004, 12, 31), date(2005, 1, 1),
                          date(2005, 2, 1), date(2005, 3, 31),
                          date(2005, 4, 1)), 1):
    MyModel.objects.create(pk=pk, pub_date=day)

Range = namedtuple('Range', ['near', 'far'])
case('date_range_ids', lambda: list(MyModel.objects.filter(
    pub_date__range=Range(date(2005, 1, 1), date(2005, 3, 31)),
).order_by('pk').values_list('pk', flat=True)))
