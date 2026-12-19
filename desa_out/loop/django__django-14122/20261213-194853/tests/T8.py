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

class Author(models.Model):
    name = models.CharField(max_length=100)
    age = models.IntegerField()

    class Meta:
        app_label = 'repro'
        ordering = ['name']

with connection.schema_editor() as editor:
    editor.create_model(Author)
for name, age in [('Charlie', 40), ('Alice', 30), ('Bob', 30)]:
    Author.objects.create(name=name, age=age)

case('names', lambda: [author.name for author in Author.objects.all()])
