from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models


class CondModel(models.Model):
    alpha = models.CharField(max_length=32)
    beta = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_cond2model'
        constraints = [models.UniqueConstraint(fields=['alpha', 'beta'], condition=models.Q(beta__isnull=False), name='repro_cond2_uniq')]


def run():
    with connection.schema_editor(collect_sql=True) as editor:
        editor.create_model(CondModel)
        table = CondModel._meta.db_table
        found = [s for s in editor.deferred_sql if 'repro_cond2_uniq' in str(s)]
        observe('found_statement', len(found) == 1)
        stmt = found[0]
        for s in editor.deferred_sql:
            if hasattr(s, 'rename_column_references'):
                s.rename_column_references(table, 'alpha', 'gamma')
        observe('columns_sql_after_rename', str(stmt.parts['columns']))
        observe('references_new', bool(stmt.references_column(table, 'gamma')))
        observe('references_old', bool(stmt.references_column(table, 'alpha')))


case('rename_deferred_conditional_unique', lambda: run())
