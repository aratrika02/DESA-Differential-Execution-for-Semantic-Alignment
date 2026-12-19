import uuid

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
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import IntegrityError, connection, models  # noqa: E402


class Sample(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(blank=True, max_length=100)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(Sample)

s0 = Sample.objects.create()
print('s0.pk =', s0.pk)
print('rows after first create:', Sample.objects.count())

s1 = Sample(pk=s0.pk, name='Test 1')
print('s1._state.adding =', s1._state.adding)
print('s1.pk =', s1.pk)

try:
    s1.save()
except IntegrityError as exc:
    print('IntegrityError raised on second save:', exc)
    print('rows after second save:', Sample.objects.count())
    print('BUG_REPRODUCED')
else:
    print('second save succeeded; rows:', Sample.objects.count())
    print('name in db:', Sample.objects.get(pk=s0.pk).name)
    print('BUG_NOT_REPRODUCED')
