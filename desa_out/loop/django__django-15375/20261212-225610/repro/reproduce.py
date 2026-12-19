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
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.db.utils import OperationalError


class Book(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_book'


with connection.schema_editor() as editor:
    editor.create_model(Book)

Book.objects.bulk_create([Book(name='b%d' % i) for i in range(5)])

print('count:', Book.objects.count())

# Sanity check: annotate() + aggregate() without default works.
print('no default:', Book.objects.annotate(idx=F('id')).aggregate(Sum('id')))

# Long form with Coalesce works.
print('coalesce:', Book.objects.annotate(idx=F('id')).aggregate(x=Coalesce(Sum('id'), 0)))

# The reported problem: aggregate with default= after annotate().
try:
    result = Book.objects.annotate(idx=F('id')).aggregate(Sum('id', default=0))
except OperationalError as exc:
    print('OperationalError:', exc)
    print('BUG_REPRODUCED')
else:
    print('result with default:', result)
    print('BUG_NOT_REPRODUCED')
