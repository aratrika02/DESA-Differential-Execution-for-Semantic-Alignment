from desa_obs import case, observe
from django.conf import settings
settings.configure(INSTALLED_APPS=[], DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}})
import django
django.setup()
from django.db import models
from django.db.migrations.state import ModelState, ProjectState


def render(include_link):
    state = ProjectState()
    state.add_model(ModelState('source', 'Source', [
        ('id', models.AutoField(primary_key=True)),
        ('targets', models.ManyToManyField('target.Target', through='bridge.MixedCaseLink')),
    ]))
    state.add_model(ModelState('target', 'Target', [('id', models.AutoField(primary_key=True))]))
    if include_link:
        state.add_model(ModelState('bridge', 'MixedCaseLink', [
            ('id', models.AutoField(primary_key=True)),
            ('source', models.ForeignKey('source.Source', models.CASCADE)),
            ('target', models.ForeignKey('target.Target', models.CASCADE)),
        ]))
    apps = state.apps
    field = apps.get_model('source', 'Source')._meta.get_field('targets')
    return field.remote_field.through is apps.get_model('bridge', 'MixedCaseLink')


case('complete_state', lambda: render(True))
case('incomplete_state', lambda: render(False))
