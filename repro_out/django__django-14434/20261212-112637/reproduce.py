"""Reproduce: Statement created by _create_unique_sql makes references_column always false.

The issue: in BaseDatabaseSchemaEditor._create_unique_sql() a Table instance is
passed as the `table` argument to Columns (via _index_columns) where a plain
table name string is expected.  Columns.references_column() then compares a
Table object with a table name string, which is never equal, so the `columns`
part of the returned Statement never reports that it references a column.
"""
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': ':memory:',
        },
    },
    INSTALLED_APPS=[],
    USE_TZ=True,
)
django.setup()

from django.db import connection, models


class UniqueModel(models.Model):
    name = models.CharField(max_length=32)
    other = models.CharField(max_length=32)

    class Meta:
        app_label = 'repro'
        db_table = 'repro_uniquemodel'


table_name = UniqueModel._meta.db_table
column_name = 'name'

with connection.schema_editor() as editor:
    editor.create_model(UniqueModel)

    # 1) Unique constraint with an explicit name: the `name` part is a plain
    #    quoted string, so only the `columns` part can report the column
    #    reference.  Because that part holds a Table instance instead of the
    #    table name, references_column() is always False.
    sql = editor._create_unique_sql(UniqueModel, [column_name], name='repro_uniq_name')
    print('SQL:', str(sql))
    columns_part = sql.parts['columns']
    print('columns part:', repr(columns_part))
    print('columns part .table:', repr(columns_part.table))
    print('columns part .table == %r: %r' % (table_name, columns_part.table == table_name))
    print('columns part .references_column(%r, %r): %r' % (
        table_name, column_name, columns_part.references_column(table_name, column_name)))
    result = sql.references_column(table_name, column_name)
    print('statement .references_column(%r, %r): %r' % (table_name, column_name, result))

    # 2) Same for the unnamed variant: the `columns` part still fails to
    #    report the reference (the statement only returns True because the
    #    IndexName part happens to hold the plain table name).
    sql_unnamed = editor._create_unique_sql(UniqueModel, [column_name])
    print('unnamed columns part .references_column(%r, %r): %r' % (
        table_name, column_name,
        sql_unnamed.parts['columns'].references_column(table_name, column_name)))

if result is False:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
