from desa_obs import case, observe
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
APPS = {
    'fonte': '''from django.db import models
class Fonte(models.Model):
    id = models.AutoField(primary_key=True)
    variaveis = models.ManyToManyField('variavel.Variavel', through='fonte_variavel.Link')
''',
    'variavel': '''from django.db import models
class Variavel(models.Model):
    id = models.AutoField(primary_key=True)
''',
    'fonte_variavel': '''from django.db import models
class Link(models.Model):
    fonte = models.ForeignKey('fonte.Fonte', on_delete=models.CASCADE)
    variavel = models.ForeignKey('variavel.Variavel', on_delete=models.CASCADE)
''',
}
INITIAL = '''from django.db import migrations, models
class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(name=%r, fields=[('id', models.AutoField(primary_key=True, serialize=False))])]
'''

def run():
    import django
    from django.conf import settings
    with TemporaryDirectory() as root:
        for label, source in APPS.items():
            package = Path(root, label)
            migrations = package / 'migrations'
            migrations.mkdir(parents=True)
            (package / '__init__.py').write_text('', encoding='utf-8')
            (package / 'models.py').write_text(source, encoding='utf-8')
            (migrations / '__init__.py').write_text('', encoding='utf-8')
            if label in ('fonte', 'variavel'):
                (migrations / '0001_initial.py').write_text(INITIAL % label.capitalize(), encoding='utf-8')
        sys.path.insert(0, root)
        settings.configure(INSTALLED_APPS=list(APPS), DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
        django.setup()
        from django.apps import apps
        from django.core.management import call_command
        call_command('migrate', verbosity=0, interactive=False)
        fonte = apps.get_model('fonte', 'Fonte').objects.create()
        variavel = apps.get_model('variavel', 'Variavel').objects.create()
        call_command('makemigrations', *APPS, verbosity=0, interactive=False)
        call_command('migrate', 'fonte', verbosity=0, interactive=False)
        fonte.variaveis.add(variavel)
        return list(fonte.variaveis.values_list('pk', flat=True)) == [variavel.pk]

case('add_relationship', lambda: run())