import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        }
    },
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=False,
)
django.setup()

from django.db import connection, models


class Dimension(models.Model):
    order = models.IntegerField()
    name = models.CharField(max_length=20)

    class Meta:
        app_label = 'repro'


with connection.schema_editor() as editor:
    editor.create_model(Dimension)

names = ['boeksoort', 'grootboek', 'kenteken', 'activa', 'x5', 'x6', 'x7', 'x8', 'x9']
for i, name in enumerate(names):
    Dimension.objects.create(pk=10 + i, order=i, name=name)

print('all ids:', list(Dimension.objects.values_list('id', flat=True)))

qs = (
    Dimension.objects.filter(pk__in=[10, 11])
    .union(Dimension.objects.filter(pk__in=[16, 17]))
    .order_by('order')
)
print('union qs:', qs)

# This causes re-evaluation of the original qs to break.
derived = qs.order_by().values_list('pk', flat=True)
print('derived:', list(derived))

try:
    print('original qs again:', qs)
except Exception as exc:
    print('EXCEPTION TYPE:', type(exc).__module__ + '.' + type(exc).__name__)
    print('EXCEPTION MESSAGE:', exc)
    if type(exc).__name__ == 'ProgrammingError':
        print('BUG_REPRODUCED')
    else:
        raise
else:
    print('BUG_NOT_REPRODUCED')
