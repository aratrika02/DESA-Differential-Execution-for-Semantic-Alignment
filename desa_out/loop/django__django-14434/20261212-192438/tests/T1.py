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
        statement = editor._create_unique_sql(UniqueModel, ['name'], name='repro_uniq_name')
        observe('references_name', statement.references_column(UniqueModel._meta.db_table, 'name'))


case('named_unique_reference', lambda: run())
