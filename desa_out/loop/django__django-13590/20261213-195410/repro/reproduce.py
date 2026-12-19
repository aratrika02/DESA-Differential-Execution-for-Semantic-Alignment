import collections
import os
import sys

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


class MyModel(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(MyModel)

MyModel.objects.create(name='a')
MyModel.objects.create(name='b')

Range = collections.namedtuple('Range', ['near', 'far'])

print('Django version:', django.get_version())

try:
    qs = MyModel.objects.filter(id__range=Range(1, 2))
    print('Query:', qs.query)
    result = list(qs)
    print('Result:', result)
except TypeError as exc:
    print('TypeError:', exc)
    print('BUG_REPRODUCED')
    sys.exit(0)

print('BUG_NOT_REPRODUCED')
