from desa_obs import case, observe
import django
from django.conf import settings
settings.configure(
    INSTALLED_APPS=['django.contrib.contenttypes', 'django.contrib.auth'],
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
)
django.setup()

from django.db import models
from django.db.migrations.state import ModelState, ProjectState


def render_clashing_state():
    state = ProjectState()
    state.add_model(ModelState('testapp', 'Readable', [
        ('id', models.AutoField(primary_key=True)), ('title', models.CharField(max_length=200)),
    ]))
    state.add_model(ModelState('testapp', 'Book', [
        ('readable_ptr', models.OneToOneField('testapp.Readable', models.CASCADE, parent_link=True, primary_key=True)),
        ('title', models.CharField(max_length=200)),
    ], bases=('testapp.readable',)))
    return state.apps.get_model('testapp', 'Book')._meta.label_lower


case('genuine_clash', lambda: render_clashing_state())
