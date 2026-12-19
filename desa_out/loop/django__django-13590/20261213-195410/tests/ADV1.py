from desa_obs import case, observe
from collections import namedtuple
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
from django.db.models import Q
from django.db.models.sql.query import Query


class MyModel(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(MyModel)
for pk in (1, 2, 3):
    MyModel.objects.create(pk=pk, name=str(pk))

Range = namedtuple('Range', ['near', 'far'])


def build_where_rhs():
    query = Query(MyModel)
    where = query.build_where(Q(id__range=Range(1, 2)))
    return list(where.children[0].rhs)


case('build_where_range_rhs', build_where_rhs)
case('direct_resolve', lambda: list(Query(MyModel).resolve_lookup_value(Range(1, 2), True, True)))
case('direct_resolve_plain_tuple', lambda: list(Query(MyModel).resolve_lookup_value((1, 2), True, True)))
case('in_namedtuple_ids', lambda: list(MyModel.objects.filter(id__in=Range(1, 2)).order_by('pk').values_list('pk', flat=True)))
