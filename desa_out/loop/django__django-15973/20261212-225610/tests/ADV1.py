from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
APPS = {
    'variavel': '''from django.db import models
class VariavelModel(models.Model):
    class Meta:
        db_table = 'variaveis'
''',
    'fonte_variavel': '''from django.db import models
class FonteVariavelModel(models.Model):
    fonte = models.ForeignKey('fonte.FonteModel', on_delete=models.CASCADE)
    variavel = models.ForeignKey('variavel.VariavelModel', on_delete=models.CASCADE)
    class Meta:
        db_table = 'fontes_variaveis'
''',
    'fonte': '''from django.db import models
class FonteModel(models.Model):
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
        settings.configure(INSTALLED_APPS=list(APPS), DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
        django.setup()
        from django.core.management import call_command
        from django.db import connection
        names = {'fontes', 'fontes_variaveis', 'variaveis'}
        call_command('makemigrations', *APPS, verbosity=0, interactive=False)
        call_command('migrate', verbosity=0, interactive=False)
        call_command('migrate', 'fonte', 'zero', verbosity=0, interactive=False)
        after_zero = sorted(set(connection.introspection.table_names()) & names)
        call_command('migrate', verbosity=0, interactive=False)
        after_reapply = sorted(set(connection.introspection.table_names()) & names)
        return {'after_zero': after_zero, 'after_reapply': after_reapply}

case('unapply_reapply_tables', lambda: run())
