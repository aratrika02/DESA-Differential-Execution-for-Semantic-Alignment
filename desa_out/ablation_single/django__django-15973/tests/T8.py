from desa_obs import case, observe
from unittest.mock import patch
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import connection, migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.questioner import MigrationQuestioner


def run():
    executor = MigrationExecutor(connection)
    graph = executor.loader.graph
    initial = migrations.Migration('0001_initial', 'catalog')
    initial.operations = [migrations.CreateModel(name, [('id', models.AutoField(primary_key=True))]) for name in ('Shelf', 'Label')]
    graph.add_node(('catalog', initial.name), initial)
    before = graph.make_state()
    after = before.clone()
    migrations.CreateModel('Link', [
        ('id', models.AutoField(primary_key=True)),
        ('shelf', models.ForeignKey('catalog.Shelf', models.CASCADE)),
        ('label', models.ForeignKey('catalog.Label', models.CASCADE)),
    ]).state_forwards('junction', after)
    migrations.AddField('shelf', 'labels', models.ManyToManyField('catalog.Label', through='junction.Link')).state_forwards('catalog', after)
    changes = MigrationAutodetector(before, after, MigrationQuestioner({'ask_initial': True})).changes(graph)
    generated = [m for group in changes.values() for m in group]
    for m in generated:
        graph.add_node((m.app_label, m.name), m)
    for m in generated:
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)
    graph.ensure_not_cyclic()
    with patch.object(connection.SchemaEditorClass, 'add_field', BaseDatabaseSchemaEditor.add_field):
        apps = executor.migrate(graph.leaf_nodes()).apps
    shelf = apps.get_model('catalog', 'Shelf').objects.create()
    label = apps.get_model('catalog', 'Label').objects.create(id=7)
    apps.get_model('junction', 'Link').objects.create(shelf=shelf, label=label)
    return list(shelf.labels.order_by('pk').values_list('pk', flat=True))


case('base_editor_added_relationship', lambda: run())
