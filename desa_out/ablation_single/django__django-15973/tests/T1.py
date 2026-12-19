from desa_obs import case, observe
from datetime import date
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import connection, models
from django.db.migrations.autodetector import MigrationAutodetector
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.questioner import MigrationQuestioner
from django.db.migrations.state import ModelState, ProjectState


def run():
    before = ProjectState()
    after = ProjectState()
    after.add_model(ModelState('fonte', 'FonteModel', [
        ('id', models.BigAutoField(primary_key=True)),
        ('nome', models.TextField(unique=True)), ('descricao', models.TextField()),
        ('data_inicial', models.DateField()), ('data_final', models.DateField(null=True, blank=True)),
        ('variaveis', models.ManyToManyField('variavel.VariavelModel', through='fonte_variavel.FonteVariavelModel')),
    ], options={'db_table': 'fontes'}))
    after.add_model(ModelState('variavel', 'VariavelModel', [
        ('id', models.BigAutoField(primary_key=True)),
        ('nome', models.TextField(unique=True)), ('descricao', models.TextField()),
    ], options={'db_table': 'variaveis'}))
    after.add_model(ModelState('fonte_variavel', 'FonteVariavelModel', [
        ('id', models.BigAutoField(primary_key=True)),
        ('variavel', models.ForeignKey('variavel.VariavelModel', models.CASCADE)),
        ('fonte', models.ForeignKey('fonte.FonteModel', models.CASCADE)),
    ], options={'db_table': 'fontes_variaveis'}))
    executor = MigrationExecutor(connection)
    graph = executor.loader.graph
    changes = MigrationAutodetector(before, after, MigrationQuestioner({'ask_initial': True})).changes(graph)
    generated = [m for group in changes.values() for m in group]
    for m in generated:
        graph.add_node((m.app_label, m.name), m)
    for m in generated:
        for dep in m.dependencies:
            graph.add_dependency(m, (m.app_label, m.name), dep)
    graph.ensure_not_cyclic()
    apps = executor.migrate(graph.leaf_nodes()).apps
    Fonte = apps.get_model('fonte', 'FonteModel')
    Variavel = apps.get_model('variavel', 'VariavelModel')
    Link = apps.get_model('fonte_variavel', 'FonteVariavelModel')
    source = Fonte.objects.create(nome='estacao', descricao='', data_inicial=date(2020, 1, 1))
    linked = Variavel.objects.create(nome='chuva', descricao='')
    Variavel.objects.create(nome='vento', descricao='')
    Link.objects.create(fonte=source, variavel=linked)
    return list(source.variaveis.order_by('nome').values_list('nome', flat=True))


case('migrated_relationship', lambda: run())
