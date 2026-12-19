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


class Foo(models.Model):
    uuid = models.AutoField(primary_key=True)
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'
        ordering = ['name']


with connection.schema_editor() as editor:
    editor.create_model(Foo)

qs = Foo.objects.all()
print('qs SQL:', str(qs.query))
print('qs.ordered:', qs.ordered)
print('qs.query.default_ordering:', qs.query.default_ordering)

qs2 = Foo.objects.annotate(Count('pk')).all()
sql2 = str(qs2.query)
print('qs2 SQL:', sql2)
print('qs2.ordered:', qs2.ordered)
print('qs2.query.default_ordering:', qs2.query.default_ordering)

has_order_by = 'ORDER BY' in sql2.upper()
print('qs2 SQL has ORDER BY:', has_order_by)

if qs2.ordered and not has_order_by:
    print('BUG: qs2.ordered is True but the SQL has no ORDER BY clause')
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
