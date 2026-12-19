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
    shelf = models.CharField(max_length=1)
    pages = models.IntegerField(null=True)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'

with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(shelf=s, pages=p) for s, p in [('a', 2), ('a', 3), ('b', None), ('c', 7)]])

qs = Book.objects.values('shelf').annotate(group_pages=Sum('pages', default=4))
case('sum_of_group_totals', lambda: qs.aggregate(all_pages=Sum('group_pages', default=90)))
case('group_totals', lambda: list(qs.order_by('shelf')))
case('group_count', lambda: qs.count())
