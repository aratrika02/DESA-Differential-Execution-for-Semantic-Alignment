from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


class AltModel(models.Model):
    alpha = models.CharField(max_length=32)
    beta = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_altmodel'
        constraints = [models.UniqueConstraint(fields=['alpha', 'beta'], condition=models.Q(beta__isnull=False), name='repro_alt_uniq')]


def run():
    with connection.schema_editor(collect_sql=True) as editor:
        editor.create_model(AltModel)
        table = AltModel._meta.db_table
        found = [s for s in editor.deferred_sql if 'repro_alt_uniq' in str(s)]
        observe('found_statement', len(found) == 1)
        stmt = found[0]
        old_field = AltModel._meta.get_field('alpha')
        new_field = models.CharField(max_length=32)
        new_field.set_attributes_from_name('gamma')
        old_params = old_field.db_parameters(connection)
        new_params = new_field.db_parameters(connection)
        BaseDatabaseSchemaEditor._alter_field(
            editor, AltModel, old_field, new_field,
            old_params['type'], new_params['type'], old_params, new_params,
        )
        observe('columns_sql_after', str(stmt.parts['columns']))
        observe('references_new', bool(stmt.references_column(table, 'gamma')))
        observe('references_old', bool(stmt.references_column(table, 'alpha')))


case('alter_field_renames_deferred_unique', lambda: run())
