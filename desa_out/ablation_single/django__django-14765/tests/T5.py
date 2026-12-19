from desa_obs import case, observe
import django
from django.conf import settings

settings.configure(
    DEBUG=True,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    USE_TZ=True,
)
django.setup()

from django.db import migrations, models
from django.db.migrations.graph import MigrationGraph

def graph_state(at_end):
    graph = MigrationGraph()
    node = ('example', '0001_initial')
    migration = migrations.Migration(node[1], node[0])
    migration.operations = [migrations.CreateModel('Widget', [('id', models.AutoField(primary_key=True))])]
    graph.add_node(node, migration)
    state = graph.make_state(nodes=[node], at_end=at_end, real_apps={'contenttypes'})
    return {'includes_widget': ('example', 'widget') in state.models,
            'includes_real_app': 'contenttypes' in state.real_apps}

case('before_migration', lambda: graph_state(False))
case('after_migration', lambda: graph_state(True))
