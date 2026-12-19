from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models


class UniqueModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_uniquemodel'


def run():
    with connection.schema_editor() as editor:
        editor.create_model(UniqueModel)
        editor.execute(editor._create_unique_sql(UniqueModel, ['name'], name='repro_uniq_name'))
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, UniqueModel._meta.db_table)
    key = constraints.get('repro_uniq_name', {})
    observe('named_key_is_unique', key.get('unique'))
    observe('named_key_columns', key.get('columns'))


case('execute_named_unique_sql', lambda: run())
