from desa_obs import case, observe
import sys

sys.dont_write_bytecode = True
READY = []

def setup():
    if READY:
        return
    import django
    from django.conf import settings
    settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}, DEFAULT_AUTO_FIELD='django.db.models.BigAutoField')
    django.setup()
    READY.append(1)

def models(through_name):
    from django.db import models as m
    from django.db.migrations.state import ModelState
    return [
        ModelState('fonte', 'FonteModel', [
            ('id', m.AutoField(primary_key=True)),
            ('variaveis', m.ManyToManyField('variavel.VariavelModel', through='fonte_variavel.' + through_name)),
        ]),
        ModelState('variavel', 'VariavelModel', [('id', m.AutoField(primary_key=True))]),
        ModelState('fonte_variavel', through_name, [
            ('id', m.AutoField(primary_key=True)),
            ('fonte', m.ForeignKey('fonte.FonteModel', on_delete=m.CASCADE)),
            ('variavel', m.ForeignKey('variavel.VariavelModel', on_delete=m.CASCADE)),
        ]),
    ]

def state(model_states):
    from django.db.migrations.state import ProjectState
    s = ProjectState()
    for ms in model_states:
        s.add_model(ms)
    return s

def detect(before, after, questioner=None):
    from django.db.migrations.autodetector import MigrationAutodetector
    from django.db.migrations.questioner import MigrationQuestioner
    q = questioner or MigrationQuestioner({'ask_initial': True})
    return MigrationAutodetector(state(before), state(after), q)._detect_changes()

def carries_m2m(migration):
    for op in migration.operations:
        if op.__class__.__name__ == 'AddField' and op.name == 'variaveis':
            return True
        if op.__class__.__name__ == 'CreateModel' and any(n == 'variaveis' for n, _ in op.fields):
            return True
    return False

def create_deps():
    setup()
    changes = detect([], models('FonteVariavelModel'))
    migs = [m for m in changes.get('fonte', []) if carries_m2m(m)]
    ok = bool(migs) and all(any(d[0] == 'fonte_variavel' for d in m.dependencies) for m in migs)
    return ok

def rename_through():
    setup()
    from django.db.migrations.questioner import MigrationQuestioner
    class Q(MigrationQuestioner):
        def ask_rename_model(self, old_model_state, new_model_state):
            return True
    changes = detect(models('OldLink'), models('NewLink'), Q())
    return {app: sorted(op.__class__.__name__ for m in migs for op in m.operations) for app, migs in sorted(changes.items())}

case('m2m_migration_depends_on_through_app', create_deps)
case('rename_through_ops', rename_through)
