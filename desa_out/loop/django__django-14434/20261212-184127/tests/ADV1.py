from desa_obs import case, observe
import re
import django
from django.conf import settings

settings.configure(DEBUG=True, DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, INSTALLED_APPS=[], USE_TZ=True)
django.setup()
from django.db import connection, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


class CondModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_condmodel2'
        constraints = [models.UniqueConstraint(fields=['name', 'other'], condition=models.Q(other__isnull=False), name='repro_cond_uniq2')]


def run():
    with connection.schema_editor(collect_sql=True) as editor:
        editor.create_model(CondModel)
        old_field = CondModel._meta.get_field('name')
        new_field = models.CharField(max_length=32)
        new_field.set_attributes_from_name('renamed')
        old_params = old_field.db_parameters(connection=editor.connection)
        new_params = new_field.db_parameters(connection=editor.connection)
        BaseDatabaseSchemaEditor._alter_field(editor, CondModel, old_field, new_field, old_params['type'], new_params['type'], old_params, new_params)
        stmts = [s for s in editor.deferred_sql if 'repro_cond_uniq2' in str(s)]
        observe('count', len(stmts))
        observe('words', re.findall(r'\w+', str(stmts[0])))
        observe('refs_new', stmts[0].references_column('repro_condmodel2', 'renamed'))


case('alter_field_rename_unique', lambda: run())
