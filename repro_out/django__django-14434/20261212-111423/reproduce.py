import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, models
from django.db.models import Q


class Author(models.Model):
    name = models.CharField(max_length=100)
    age = models.IntegerField()

    class Meta:
        app_label = 'repro'


table = Author._meta.db_table
column = Author._meta.get_field('name').column

with connection.schema_editor() as editor:
    editor.create_model(Author)
    # A named partial unique constraint is created as a unique index and its
    # statement is deferred (see BaseDatabaseSchemaEditor._unique_sql()).
    constraint = models.UniqueConstraint(
        fields=['name'], condition=Q(age__gt=0), name='uniq_author_name',
    )
    editor.add_constraint(Author, constraint)
    stmt = editor.deferred_sql[-1]
    print('deferred statement:', stmt)
    print('statement.parts["columns"]:', repr(stmt.parts['columns']))
    print('statement.parts["columns"].table:', repr(stmt.parts['columns'].table))
    print('references_table(%r) -> %r' % (table, stmt.references_table(table)))
    result = stmt.references_column(table, column)
    print('references_column(%r, %r) -> %r' % (table, column, result))

    # Consequence: remove_field() drops deferred statements that reference the
    # removed column, but this one is not recognized as referencing it.
    still_there = [s for s in editor.deferred_sql if s.references_column(table, column)]
    print('deferred statements recognized as referencing the column:', still_there)

if result is not True:
    print('BUG_REPRODUCED')
else:
    print('BUG_NOT_REPRODUCED')
