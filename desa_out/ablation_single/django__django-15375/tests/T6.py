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

class Book(models.Model):
    pages = models.IntegerField()

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.create(pages=4)

qs = Book.objects.annotate(idx=F('id')).filter(pages__gt=100)
case('empty_with_default', lambda: qs.aggregate(Sum('pages', default=21)))
case('empty_without_default', lambda: qs.aggregate(Sum('pages')))
