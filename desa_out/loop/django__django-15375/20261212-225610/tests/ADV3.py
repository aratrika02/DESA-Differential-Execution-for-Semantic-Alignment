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
from django.db.models import F, Sum, Avg


class Book(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'


with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(name='b%d' % i) for i in range(5)])

case("agg_default_after_annotate", lambda: Book.objects.annotate(idx=F('id')).aggregate(total=Sum('id', default=Avg('id'))))
case("agg_default_plain", lambda: Book.objects.aggregate(total=Sum('id', default=Avg('id'))))
