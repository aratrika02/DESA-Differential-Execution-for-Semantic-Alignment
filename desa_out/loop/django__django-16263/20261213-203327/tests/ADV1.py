from desa_obs import case, observe
import sys
import types

import django
from django.conf import settings

app_module = types.ModuleType('repro_app')
app_module.__path__ = ['/tmp/repro_app']
sys.modules['repro_app'] = app_module
settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=['repro_app'], USE_TZ=True)
django.setup()

from django.db import connection, models
from django.db.models import Count
from django.db.models.functions import Lower
from django.test.utils import CaptureQueriesContext


class Book(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro_app'


class Chapter(models.Model):
    book = models.ForeignKey(Book, models.CASCADE, related_name='chapters')
    title = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro_app'


with connection.schema_editor() as editor:
    editor.create_model(Book)
    editor.create_model(Chapter)

b1 = Book.objects.create(name='b1')
b2 = Book.objects.create(name='b2')
Book.objects.create(name='b3')
Chapter.objects.create(book=b1, title='c1')
Chapter.objects.create(book=b1, title='c2')
Chapter.objects.create(book=b2, title='c3')


def count_sql(obs_name, qs):
    with CaptureQueriesContext(connection) as ctx:
        value = qs.count()
    observe(obs_name, '\n'.join(q['sql'].lower() for q in ctx.captured_queries))
    return value


case('lower_count', lambda: count_sql('lower_sql', Book.objects.annotate(lower_name=Lower('name'))))
case('mixed_count', lambda: count_sql(
    'mixed_sql',
    Book.objects.annotate(a=Count('chapters')).annotate(b=Lower('name')).filter(b='b1'),
))
case('exists_annotated', lambda: Book.objects.annotate(a=Count('chapters')).exists())
case('exists_filtered_empty', lambda: Book.objects.annotate(a=Count('chapters')).filter(name='zzz').exists())
case('union_count', lambda: Book.objects.filter(name__in=['b1', 'b2']).values('name').union(Book.objects.filter(name='b1').values('name')).count())
case('agg_unused', lambda: Book.objects.annotate(a=Count('chapters')).aggregate(n=Count('id')))
