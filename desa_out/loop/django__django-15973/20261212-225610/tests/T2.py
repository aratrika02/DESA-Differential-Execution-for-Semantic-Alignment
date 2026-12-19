from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
APPS = {
    'fonte': '''from django.db import models
class VariavelModel(models.Model):
    pass
class FonteModel(models.Model):
    variaveis = models.ManyToManyField('fonte.VariavelModel', through='fonte_variavel.FonteVariavelModel')
''',
    'fonte_variavel': '''from django.db import models
class FonteVariavelModel(models.Model):
    fonte = models.ForeignKey('fonte.FonteModel', on_delete=models.CASCADE)
    variavel = models.ForeignKey('fonte.VariavelModel', on_delete=models.CASCADE)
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
        settings.configure(INSTALLED_APPS=list(APPS), DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
        django.setup()
        from django.apps import apps
        from django.core.management import call_command
        call_command('makemigrations', *APPS, verbosity=0, interactive=False)
        call_command('migrate', verbosity=0, interactive=False)
        fonte = apps.get_model('fonte', 'FonteModel').objects.create()
        variavel = apps.get_model('fonte', 'VariavelModel').objects.create()
        fonte.variaveis.add(variavel)
        return list(fonte.variaveis.values_list('pk', flat=True)) == [variavel.pk]

case('external_through_only', lambda: run())