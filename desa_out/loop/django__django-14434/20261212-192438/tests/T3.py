from desa_obs import case, observe
import re
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models


class UniqueModel(models.Model):
    name = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_uniquemodel'


def run():
    with connection.schema_editor() as editor:
        statement = editor._create_unique_sql(UniqueModel, ['name'], name='repro_uniq_name')
        table = UniqueModel._meta.db_table
        statement.rename_column_references(table, 'name', 'renamed')
        observe('sql_words', re.findall(r'\b\w+\b', str(statement)))
        observe('references_renamed', statement.references_column(table, 'renamed'))
        observe('references_old', statement.references_column(table, 'name'))


case('rename_unique_column', lambda: run())
