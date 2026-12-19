from desa_obs import case, observe
import re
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
from django.db.models import Count

class Author(models.Model):
    name = models.CharField(max_length=100)
    age = models.IntegerField()

    class Meta:
        app_label = 'repro'
        ordering = ['name']

with connection.schema_editor() as editor:
    editor.create_model(Author)
for name, age in [('Alice', 30), ('Bob', 30), ('Charlie', 40)]:
    Author.objects.create(name=name, age=age)

def run():
    qs = Author.objects.values('age').annotate(cnt=Count('id'))
    rows = sorted(qs, key=lambda row: (row['age'], row['cnt']))
    sql = connection.queries[-1]['sql']
    group = re.search(r'\bGROUP\s+BY\s+(.+?)(?=\s+(?:HAVING|ORDER\s+BY|LIMIT|OFFSET)\b|$)', sql, re.I | re.S)
    observe('name_in_group_by', bool(group and re.search(r'\bname\b', group.group(1), re.I)))
    observe('name_in_order_by', bool(re.search(r'\bORDER\s+BY\s+.*\bname\b', sql, re.I | re.S)))
    return rows

case('rows', lambda: run())
