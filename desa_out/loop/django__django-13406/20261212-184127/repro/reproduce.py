"""Reproduce: pickling a Query built with values()/annotate() and re-attaching it
to a fresh queryset yields model instances instead of dicts, and evaluating
crashes with AttributeError: 'NoneType' object has no attribute 'attname'.
"""
import pickle

from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)

import django

django.setup()

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import Sum

with connection.schema_editor() as editor:
    editor.create_model(ContentType)

ContentType.objects.create(app_label='wood', model='foo')
ContentType.objects.create(app_label='plastic', model='bar')
ContentType.objects.create(app_label='wood', model='baz')

prices = ContentType.objects.values('app_label').annotate(total_price=Sum('id'))
print('prices:', prices)
print('type(prices[0]):', type(prices[0]))

prices2 = ContentType.objects.all()
prices2.query = pickle.loads(pickle.dumps(prices.query))
print('type(prices2[0]):', type(prices2[0]))

try:
    print(prices2)
except AttributeError as exc:
    print('AttributeError:', exc)
    if "'NoneType' object has no attribute 'attname'" in str(exc):
        print('BUG_REPRODUCED')
    else:
        print('BUG_NOT_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
