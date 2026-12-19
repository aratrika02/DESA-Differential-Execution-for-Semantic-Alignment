from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=False,
)
django.setup()

from django.db import connection, models

class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        app_label = 'repro'

with connection.schema_editor() as editor:
    editor.create_model(Note)

def update_empty():
    result = Note.objects.bulk_update([], ['note'])
    observe('is_integer_count', isinstance(result, int) and not isinstance(result, bool))
    return result

start = len(connection.queries)
case('matched', lambda: update_empty())
observe('queries', len(connection.queries) - start)
