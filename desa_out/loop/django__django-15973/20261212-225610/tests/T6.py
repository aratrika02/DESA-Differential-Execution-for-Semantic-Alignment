from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True

def run():
    import django
    from django.conf import settings
    settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
    django.setup()
    from django.db import models
    from django.db.migrations.state import ModelState, ProjectState
    state = ProjectState()
    state.add_model(ModelState('fonte', 'FonteModel', [
        ('id', models.AutoField(primary_key=True)),
        ('variaveis', models.ManyToManyField('variavel.VariavelModel', through='fonte_variavel.FonteVariavelModel')),
    ]))
    state.add_model(ModelState('variavel', 'VariavelModel', [('id', models.AutoField(primary_key=True))]))
    state.add_model(ModelState('fonte_variavel', 'FonteVariavelModel', [
        ('id', models.AutoField(primary_key=True)),
        ('fonte', models.ForeignKey('fonte.FonteModel', on_delete=models.CASCADE)),
        ('variavel', models.ForeignKey('variavel.VariavelModel', on_delete=models.CASCADE)),
    ]))
    historical = state.apps
    fonte = historical.get_model('fonte', 'FonteModel')
    through = historical.get_model('fonte_variavel', 'FonteVariavelModel')
    return fonte.variaveis.through is through

case('resolved_through', lambda: run())