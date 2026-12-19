from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    USE_TZ=True,
)
django.setup()

from django.db import connection, migrations, models
from django.db.migrations.state import ModelState, ProjectState


class Pony(models.Model):
    name = models.CharField(max_length=10)
    weight = models.IntegerField()

    class Meta:
        app_label = 'adv3'
        unique_together = [('name', 'weight')]
        index_together = [('name', 'weight')]


s0 = ProjectState()
s0.add_model(ModelState.from_model(Pony))
idx_op = migrations.AlterIndexTogether('Pony', set())
uni_op = migrations.AlterUniqueTogether('Pony', set())
s1 = s0.clone()
idx_op.state_forwards('adv3', s1)
s2 = s1.clone()
uni_op.state_forwards('adv3', s2)


def state():
    with connection.cursor() as cursor:
        cons = connection.introspection.get_constraints(cursor, Pony._meta.db_table)
    pair = [c for c in cons.values() if c['columns'] == ['name', 'weight']]
    return {'plain_index': any(c['index'] and not c['unique'] for c in pair),
            'unique': any(c['unique'] for c in pair)}


def setup():
    with connection.schema_editor() as editor:
        editor.create_model(s0.apps.get_model('adv3', 'Pony'))


def remove_index():
    with connection.schema_editor() as editor:
        idx_op.database_forwards('adv3', editor, s0, s1)


def remove_unique():
    with connection.schema_editor() as editor:
        uni_op.database_forwards('adv3', editor, s1, s2)


def restore_unique():
    with connection.schema_editor() as editor:
        uni_op.database_backwards('adv3', editor, s2, s1)
    return state()


case('setup', setup)
case('before_state', state)
case('remove_index_op', remove_index)
case('remove_unique_op', remove_unique)
case('after_both_removed', state)
case('after_unique_restored', restore_unique)
