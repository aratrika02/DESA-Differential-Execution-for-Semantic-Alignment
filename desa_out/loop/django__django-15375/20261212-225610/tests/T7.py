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
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(name='b%d' % i) for i in range(5)])

case("nonempty_with_default", lambda: Book.objects.aggregate(total=Sum('id', default=21)))
case("empty_with_default", lambda: Book.objects.filter(pk__lt=0).aggregate(total=Sum('id', default=21)))
case("empty_without_default", lambda: Book.objects.filter(pk__lt=0).aggregate(total=Sum('id')))
