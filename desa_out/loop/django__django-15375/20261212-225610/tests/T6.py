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
from django.db.models import F, Sum
from django.db.models.functions import Coalesce

class Book(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(name='b%d' % i) for i in range(5)])

case("without_default", lambda: Book.objects.annotate(idx=F('id')).aggregate(Sum('id')))
case("explicit_coalesce", lambda: Book.objects.annotate(idx=F('id')).aggregate(x=Coalesce(Sum('id'), 0)))
