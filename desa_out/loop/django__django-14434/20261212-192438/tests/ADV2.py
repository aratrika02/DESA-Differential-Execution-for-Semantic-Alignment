from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models


class RenModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_renmodel'


def run():
    with connection.schema_editor() as editor:
        old = RenModel._meta.db_table
        new = 'repro_renamed_table'
        stmt = editor._create_unique_sql(RenModel, ['name'], name='repro_ren_uniq')
        observe('references_table_before', bool(stmt.references_table(old)))
        stmt.rename_table_references(old, new)
        observe('references_new_column_after_table_rename', bool(stmt.references_column(new, 'name')))
        observe('references_old_column_after_table_rename', bool(stmt.references_column(old, 'name')))
        observe('sql_has_new_table', new in str(stmt))
        observe('references_new_table_after', bool(stmt.references_table(new)))


case('rename_table_on_named_unique', lambda: run())
