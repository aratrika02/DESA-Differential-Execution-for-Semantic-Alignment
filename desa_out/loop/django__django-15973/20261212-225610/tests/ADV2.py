from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True
CTX = {}

def setup():
    if CTX:
        return CTX
    import django
    from django.conf import settings
    settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
    django.setup()
    from django.db import models, connection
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
    apps = state.apps
    CTX['conn'] = connection
    CTX['F'] = apps.get_model('fonte', 'FonteModel')
    CTX['V'] = apps.get_model('variavel', 'VariavelModel')
    CTX['L'] = apps.get_model('fonte_variavel', 'FonteVariavelModel')
    return CTX

def tables():
    return sorted(CTX['conn'].introspection.table_names())

def create():
    c = setup()
    with c['conn'].schema_editor() as e:
        e.create_model(c['V'])
        e.create_model(c['F'])
        e.create_model(c['L'])
    return tables()

def add():
    c = setup()
    f = c['F']._meta.get_field('variaveis')
    with c['conn'].schema_editor() as e:
        e.add_field(c['F'], f)
    return 'ok'

def alter():
    c = setup()
    f = c['F']._meta.get_field('variaveis')
    with c['conn'].schema_editor() as e:
        e.alter_field(c['F'], f, f)
    return 'ok'

def remove():
    c = setup()
    f = c['F']._meta.get_field('variaveis')
    with c['conn'].schema_editor() as e:
        e.remove_field(c['F'], f)
    return 'ok'

def delete():
    c = setup()
    with c['conn'].schema_editor() as e:
        e.delete_model(c['L'])
        e.delete_model(c['F'])
    return tables()

case('create_tables', create)
case('add_field_m2m', add)
case('alter_field_m2m', alter)
case('remove_field_m2m', remove)
case('delete_tables', delete)
