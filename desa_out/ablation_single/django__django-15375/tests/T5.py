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
from django.db.models import F, Max

class Book(models.Model):
    pages = models.IntegerField()

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(pages=3), Book(pages=5)])

qs = Book.objects.annotate(idx=F('id'))
case('annotated_max', lambda: qs.aggregate(maximum=Max('pages', default=99)))
