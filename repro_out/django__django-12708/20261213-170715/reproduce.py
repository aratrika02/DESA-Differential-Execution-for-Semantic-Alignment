import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'repro'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]


with connection.schema_editor() as editor:
    editor.create_model(Pony)

with connection.cursor() as cursor:
    constraints = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
print("constraints on %s:" % Pony._meta.db_table)
for name, info in constraints.items():
    print("  %s: columns=%s unique=%s index=%s" % (
        name, info['columns'], info['unique'], info['index']))

try:
    with connection.schema_editor() as editor:
        editor.alter_index_together(Pony, [('name', 'weight')], [])
except ValueError as exc:
    print("ValueError: %s" % exc)
    print("BUG_REPRODUCED")
else:
    print("no error raised; index_together removal succeeded")
    print("BUG_NOT_REPRODUCED")
