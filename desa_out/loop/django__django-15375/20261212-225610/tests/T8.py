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
from django.db.models import Min, Sum

class Book(models.Model):
    name = models.CharField(max_length=50)
    pages = models.IntegerField(null=True)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(name=name, pages=pages) for name, pages in [('a', None), ('a', None), ('b', 7), ('b', 8)]])

case("min_group_total", lambda: Book.objects.values('name').annotate(group_total=Sum('pages', default=6)).aggregate(smallest=Min('group_total')))
