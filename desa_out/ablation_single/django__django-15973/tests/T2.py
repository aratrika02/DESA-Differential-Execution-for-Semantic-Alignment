from desa_obs import case, observe
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.graph import MigrationGraph
from django.db.migrations.questioner import MigrationQuestioner
from django.db.migrations.state import ModelState, ProjectState


def run():
    after = ProjectState()
    after.add_model(ModelState('fonte', 'FonteModel', [
        ('id', models.AutoField(primary_key=True)),
        ('variaveis', models.ManyToManyField('fonte.VariavelModel', through='fonte_variavel.FonteVariavelModel')),
    ]))
    after.add_model(ModelState('fonte', 'VariavelModel', [('id', models.AutoField(primary_key=True))]))
    after.add_model(ModelState('fonte_variavel', 'FonteVariavelModel', [
        ('id', models.AutoField(primary_key=True)),
        ('fonte', models.ForeignKey('fonte.FonteModel', models.CASCADE)),
        ('variavel', models.ForeignKey('fonte.VariavelModel', models.CASCADE)),
    ]))
    graph = MigrationGraph()
    changes = MigrationAutodetector(ProjectState(), after, MigrationQuestioner({'ask_initial': True})).changes(graph)
    generated = [m for group in changes.values() for m in group]
    for m in generated:
        graph.add_node((m.app_label, m.name), m)
    for m in generated:
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)
    graph.ensure_not_cyclic()
    apps = graph.make_state(nodes=graph.leaf_nodes('fonte')).apps
    field = apps.get_model('fonte', 'FonteModel')._meta.get_field('variaveis')
    return field.remote_field.through is apps.get_model('fonte_variavel', 'FonteVariavelModel')


case('owner_state_resolves_through', lambda: run())
