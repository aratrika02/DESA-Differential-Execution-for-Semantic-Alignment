"""Reproduce: Meta.ordering fields must not be included in GROUP BY clause.

Model with Meta.ordering = ['name'] and a values('age').annotate(Count('id'))
query: the Meta.ordering column leaks into GROUP BY, so rows that should be
aggregated together are returned separately.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[
        'django.contrib.contenttypes',
        'django.contrib.auth',
    ],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models
from django.db.models import Count


class Author(models.Model):
    name = models.CharField(max_length=100)
    age = models.IntegerField()

    class Meta:
        app_label = 'repro'
        ordering = ['name']

    def __str__(self):
        return self.name


with connection.schema_editor() as editor:
    editor.create_model(Author)

Author.objects.create(name='Alice', age=30)
Author.objects.create(name='Bob', age=30)
Author.objects.create(name='Charlie', age=40)

qs = Author.objects.values('age').annotate(cnt=Count('id'))
sql, params = qs.query.sql_with_params()
print('SQL:', sql)
print('PARAMS:', params)

rows = list(qs)
print('ROWS:', rows)

expected = [{'age': 30, 'cnt': 2}, {'age': 40, 'cnt': 1}]
if rows != expected:
    print('WRONG AGGREGATION: expected %r, got %r' % (expected, rows))
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
