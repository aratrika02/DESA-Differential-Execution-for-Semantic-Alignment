from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


class ConditionalModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_condmodel'
        constraints = [models.UniqueConstraint(fields=['name', 'other'], condition=models.Q(other__isnull=False), name='repro_cond_uniq')]


def run():
    with connection.schema_editor(collect_sql=True) as editor:
        def has_named_unique():
            return any('repro_cond_uniq' in str(statement) for statement in editor.deferred_sql)

        editor.create_model(ConditionalModel)
        observe('named_unique_before_drop', has_named_unique())
        BaseDatabaseSchemaEditor.remove_field(editor, ConditionalModel, ConditionalModel._meta.get_field('name'))
        observe('named_unique_after_drop', has_named_unique())


case('drop_column_of_named_unique_index', lambda: run())
