from desa_obs import case, observe
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import migrations, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.questioner import MigrationQuestioner


def link(name):
    return migrations.CreateModel(name, [
        ('id', models.AutoField(primary_key=True)),
        ('shelf', models.ForeignKey('catalog.Shelf', models.CASCADE, related_name='+')),
        ('label', models.ForeignKey('catalog.Label', models.CASCADE, related_name='+')),
    ])


def run():
    graph = MigrationGraph()
    initial = migrations.Migration('0001_initial', 'catalog')
    initial.operations = [migrations.CreateModel(name, [('id', models.AutoField(primary_key=True))]) for name in ('Shelf', 'Label')]
    initial.operations += [link('OldLink'), migrations.AddField('shelf', 'labels', models.ManyToManyField('catalog.Label', through='catalog.OldLink'))]
    graph.add_node(('catalog', initial.name), initial)
    before = graph.make_state()
    after = before.clone()
    link('NewLink').state_forwards('junction', after)
    migrations.AlterField('shelf', 'labels', models.ManyToManyField('catalog.Label', through='junction.NewLink')).state_forwards('catalog', after)
    changes = MigrationAutodetector(before, after, MigrationQuestioner({'ask_initial': True})).changes(graph)
    generated = [m for group in changes.values() for m in group]
    for m in generated:
        graph.add_node((m.app_label, m.name), m)
    for m in generated:
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)
    graph.ensure_not_cyclic()
    apps = graph.make_state(nodes=graph.leaf_nodes('catalog')).apps
    return apps.get_model('catalog', 'Shelf')._meta.get_field('labels').remote_field.through._meta.label_lower


case('altered_through', lambda: run())
