from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models


class IndexedModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_idxctl'


def run():
    with connection.schema_editor() as editor:
        field = IndexedModel._meta.get_field('name')
        statement = editor._create_index_sql(IndexedModel, fields=[field])
        table = IndexedModel._meta.db_table
        observe('indexed_column', statement.references_column(table, 'name'))
        observe('wrong_table', statement.references_column('unrelated_table', 'name'))
        observe('unindexed_column', statement.references_column(table, 'other'))


case('ordinary_index_reference_control', lambda: run())
