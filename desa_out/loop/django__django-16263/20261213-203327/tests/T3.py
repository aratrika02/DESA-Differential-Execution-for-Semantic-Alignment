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
from django.db.models import Count, Max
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

def filtered_count():
    qs = Book.objects.annotate(Count('chapters'), last_title=Max('chapters__title'))
    with CaptureQueriesContext(connection) as ctx:
        value = qs.filter(chapters__count__gt=0).count()
    observe('count_sql', '\n'.join(q['sql'].lower() for q in ctx.captured_queries))
    return value

case('filtered_count', lambda: filtered_count())
