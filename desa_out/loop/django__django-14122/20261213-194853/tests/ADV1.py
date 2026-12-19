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


def group_has_name(sql):
    m = re.search(r'\bGROUP\s+BY\s+(.+?)(?=\s+(?:HAVING|ORDER\s+BY|LIMIT|OFFSET)\b|$)', sql, re.I | re.S)
    return bool(m and re.search(r'\bname\b', m.group(1), re.I))


def default_case():
    qs = Author.objects.values('age').annotate(cnt=Count('id'))
    compiler = qs.query.get_compiler('default')
    sql, params = compiler.as_sql()
    observe('default_name_in_group_by', group_has_name(sql))
    return True


def ref_case():
    qs = Author.objects.values('age').annotate(cnt=Count('id')).order_by('cnt')
    sql, params = qs.query.get_compiler('default').as_sql()
    observe('ref_name_in_group_by', group_has_name(sql))
    return list(qs)


case('default_case', default_case)
case('ref_order_rows', ref_case)
observe('ref_order_rows', [dict(r) for r in Author.objects.values('age').annotate(cnt=Count('id')).order_by('cnt')])
