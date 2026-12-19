"""Reproduce: Collector issues one fast-delete query per relation instead of
combining them per table (issue "Combine fast delete queries").

Expected (per the issue), for a self-referential m2m and for two FKs pointing
at the same table, one DELETE per table using OR:

    DELETE FROM person_friends WHERE from_id = :id OR to_id = :id
    DELETE FROM person WHERE id = :id
    DELETE FROM entry WHERE created_by_id = :id OR updated_by_id = :id
    DELETE FROM user WHERE id = :id

Observed in this checkout: two separate DELETE statements per table.
"""
import os
import sys
import tempfile

# --- a throw-away app package outside the repository, so that reverse
# --- relations are registered and the fast-delete path is reachable.
tmpdir = tempfile.mkdtemp(prefix='repro_app_')
pkg = os.path.join(tmpdir, 'reproapp')
os.makedirs(pkg)
with open(os.path.join(pkg, '__init__.py'), 'w'):
    pass
with open(os.path.join(pkg, 'models.py'), 'w') as fh:
    fh.write(
        "from django.db import models\n"
        "\n"
        "\n"
        "class Person(models.Model):\n"
        "    friends = models.ManyToManyField('self')\n"
        "\n"
        "\n"
        "class User(models.Model):\n"
        "    pass\n"
        "\n"
        "\n"
        "class Entry(models.Model):\n"
        "    created_by = models.ForeignKey(User, models.CASCADE)\n"
        "    updated_by = models.ForeignKey(User, models.CASCADE)\n"
    )
sys.path.insert(0, tmpdir)

import django  # noqa: E402
from django.conf import settings  # noqa: E402

settings.configure(
    INSTALLED_APPS=['reproapp'],
    DATABASES={'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }},
    USE_TZ=True,
)
django.setup()

from django.db import connection  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402
from reproapp.models import Entry, Person, User  # noqa: E402

with connection.schema_editor() as editor:
    editor.create_model(Person)
    editor.create_model(User)
    editor.create_model(Entry)


def delete_statements(ctx):
    return [q['sql'] for q in ctx.captured_queries
            if q['sql'].lstrip().upper().startswith('DELETE')]


def table_of(sql):
    # DELETE FROM "table" WHERE ...
    return sql.split('"')[1]


def report(title, ctx):
    stmts = delete_statements(ctx)
    print('=== %s ===' % title)
    for sql in stmts:
        print('  ' + sql)
    counts = {}
    for sql in stmts:
        table = table_of(sql)
        counts[table] = counts.get(table, 0) + 1
    print('  DELETE statements per table: %s' % counts)
    return stmts, counts


# --- scenario 1: self-referential m2m (person_friends has two FKs to person)
p1 = Person.objects.create()
p2 = Person.objects.create()
p1.friends.add(p2)
with CaptureQueriesContext(connection) as ctx1:
    p1.delete()
stmts1, counts1 = report('person.delete() with self-referential m2m', ctx1)

# --- scenario 2: two foreign keys from Entry to User
u = User.objects.create()
Entry.objects.create(created_by=u, updated_by=u)
with CaptureQueriesContext(connection) as ctx2:
    u.delete()
stmts2, counts2 = report('user.delete() with two FKs from Entry', ctx2)

# --- sanity checks: the scenario really ran and used the fast-delete path
# (a fast delete filters on the FK column, not on the pk of the related table).
assert Person.objects.count() == 1, 'person.delete() did not delete the person'
assert User.objects.count() == 0, 'user.delete() did not delete the user'
assert Entry.objects.count() == 0, 'user.delete() did not cascade to Entry'
through_table = Person.friends.through._meta.db_table
entry_table = Entry._meta.db_table
assert any('from_person_id' in sql for sql in stmts1), stmts1
assert any('created_by_id' in sql for sql in stmts2), stmts2

duplicated = []
if counts1.get(through_table, 0) > 1:
    duplicated.append('%s: %d separate DELETE queries'
                      % (through_table, counts1[through_table]))
if counts2.get(entry_table, 0) > 1:
    duplicated.append('%s: %d separate DELETE queries'
                      % (entry_table, counts2[entry_table]))

if duplicated:
    print('Fast deletes were not combined per table: %s' % '; '.join(duplicated))
    print('BUG_REPRODUCED')
else:
    print('Fast deletes were combined per table.')
    print('BUG_NOT_REPRODUCED')
