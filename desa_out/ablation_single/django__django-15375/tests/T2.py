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
from django.db.models import Sum

class Book(models.Model):
    pages = models.IntegerField()

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(id=i, pages=i) for i in range(1, 5)])

qs = Book.objects.order_by('id')[:2]
case('sliced_sum', lambda: qs.aggregate(Sum('pages', default=0)))
