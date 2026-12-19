from desa_obs import case, observe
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

def grouped():
    return Author.objects.values('age').annotate(cnt=Count('id'))

case('default_ordered', lambda: grouped().ordered)
case('explicit_ordered', lambda: grouped().order_by('-age').ordered)
case('explicit_rows', lambda: list(grouped().order_by('-age')))
