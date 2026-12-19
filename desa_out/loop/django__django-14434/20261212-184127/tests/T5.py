from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


class PairModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_utmodel'
        unique_together = (('name', 'other'),)


def run():
    with connection.schema_editor(collect_sql=True) as editor:
        editor.create_model(PairModel)
        table = PairModel._meta.db_table
        observe('deferred_reference_before_drop', any(statement.references_column(table, 'name') for statement in editor.deferred_sql))
        BaseDatabaseSchemaEditor.remove_field(editor, PairModel, PairModel._meta.get_field('name'))
        observe('deferred_count_after_drop', len(editor.deferred_sql))


case('drop_column_of_unique_together', lambda: run())
