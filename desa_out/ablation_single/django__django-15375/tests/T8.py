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
from django.db.models import Avg, Q, Sum

class Book(models.Model):
    pages = models.IntegerField()
    price = models.FloatField()

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(pages=20, price=7.0), Book(pages=40, price=11.0)])

def total_below(limit):
    return Book.objects.aggregate(total=Sum('price', filter=Q(pages__lt=limit), default=Avg('pages') / 10.0))

case('filter_matches_nothing', lambda: total_below(0))
case('filter_matches_one', lambda: total_below(30))
