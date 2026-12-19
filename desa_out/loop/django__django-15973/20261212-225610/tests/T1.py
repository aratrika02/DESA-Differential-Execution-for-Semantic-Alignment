from desa_obs import case, observe
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
APPS = {
    'variavel': '''from django.db import models
class VariavelModel(models.Model):
    nome = models.TextField(unique=True)
    descricao = models.TextField()
    class Meta:
        db_table = 'variaveis'
''',
    'fonte_variavel': '''from django.db import models
class FonteVariavelModel(models.Model):
    variavel = models.ForeignKey('variavel.VariavelModel', on_delete=models.CASCADE)
    fonte = models.ForeignKey('fonte.FonteModel', on_delete=models.CASCADE)
    class Meta:
        db_table = 'fontes_variaveis'
''',
    'fonte': '''from django.db import models
class FonteModel(models.Model):
    nome = models.TextField(unique=True)
    descricao = models.TextField()
    data_inicial = models.DateField()
    data_final = models.DateField(blank=True, null=True)
    variaveis = models.ManyToManyField('variavel.VariavelModel', through='fonte_variavel.FonteVariavelModel')
    class Meta:
        db_table = 'fontes'
''',
}

def run():
    import django
    from django.conf import settings
    with TemporaryDirectory() as root:
        for label, source in APPS.items():
            package = Path(root, label)
            package.mkdir()
            (package / '__init__.py').write_text('', encoding='utf-8')
            (package / 'models.py').write_text(source, encoding='utf-8')
        sys.path.insert(0, root)
        settings.configure(INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth', *APPS], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField', USE_TZ=True)
        django.setup()
        from django.core.management import call_command
        from django.db import connection
        from django.db.migrations.loader import MigrationLoader
        call_command('makemigrations', *APPS, verbosity=0, interactive=False)
        call_command('migrate', verbosity=0, interactive=False)
        historical = MigrationLoader(connection).project_state().apps
        Fonte = historical.get_model('fonte', 'FonteModel')
        Variavel = historical.get_model('variavel', 'VariavelModel')
        Link = historical.get_model('fonte_variavel', 'FonteVariavelModel')
        fonte = Fonte.objects.create(nome='station', descricao='', data_inicial=date(2022, 8, 17))
        variavel = Variavel.objects.create(nome='temperature', descricao='')
        fonte.variaveis.add(variavel)
        return [list(fonte.variaveis.values_list('nome', flat=True)), Link.objects.filter(fonte_id=fonte.pk, variavel_id=variavel.pk).count()]

case('migrate_and_query', lambda: run())